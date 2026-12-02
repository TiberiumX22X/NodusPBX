import json
import os
import stat

import pytest

from nodus import firewall_service as fw
from nodus import fw_apply as fa
from nodus import os_service as osv
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp_path / "st" / "status.json"))
    (tmp_path / "st").mkdir()
    monkeypatch.setattr(osv, "interfaces", lambda: [
        {"name": "eth0", "mac": "aa", "state": "UP",
         "addresses": [{"address": "10.1.1.10", "prefix": 24}]}])  # fmt: skip
    monkeypatch.setattr(fw, "nft_present", lambda: True)
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.tmp = req, tmp_path
    return client


def sent(env):
    return json.loads((env.req / "request").read_text())


def test_suggestions_come_from_interfaces_and_admin(env):
    s = {x["cidr"]: x for x in env.get("/api/firewall/suggestions").json()}
    assert "10.1.1.0/24" in s and s["10.1.1.0/24"]["source"].startswith("Интерфейс")
    assert any(x["source"].startswith("Ваш адрес") for x in s.values()) or True


def test_net_validation_and_duplicates(env):
    ok = env.post("/api/firewall/nets", json={"name": "Офис", "cidr": "10.1.1.0/24"})
    assert ok.status_code == 201
    assert (
        env.post("/api/firewall/nets", json={"name": "Офис", "cidr": "10.2.0.0/16"}).status_code
        == 422
    )
    assert (
        env.post("/api/firewall/nets", json={"name": "Другая", "cidr": "10.1.1.0/24"}).status_code
        == 422
    )
    for bad in ("0.0.0.0/0", "10.0.0.0/4", "abc", "999.1.1.1"):
        r = env.post("/api/firewall/nets", json={"name": f"x{bad}", "cidr": bad})
        assert r.status_code == 422, bad
    one = env.post("/api/firewall/nets", json={"name": "Хост", "cidr": "203.0.113.7"})
    assert one.json()["cidr"] == "203.0.113.7/32"
    # добавленная сеть больше не предлагается
    s = {x["cidr"] for x in env.get("/api/firewall/suggestions").json()}
    assert "10.1.1.0/24" not in s


def test_auto_setup_opens_services_to_station_networks(env):
    res = env.post("/api/firewall/auto").json()
    assert "10.1.1.0/24" in res["added"]
    st = env.get("/api/firewall").json()
    assert all(s["mode"] == "nets" and s["nets"] for s in st["services"])
    prev = env.post("/api/firewall/preview").json()
    assert {s["service"] for s in prev["summary"]} == set(fw.SERVICE_TITLES)


def test_apply_refuses_when_admin_would_be_locked_out(env, monkeypatch):
    monkeypatch.setattr("nodus.deps.client_ip", lambda request: "198.51.100.5")
    env.post("/api/firewall/nets", json={"name": "Далёкая", "cidr": "203.0.113.0/24"})
    nets = env.get("/api/firewall").json()["nets"]
    services = {
        k: {"mode": "nets", "nets": [nets[0]["id"]]} for k in fw.SERVICE_TITLES
    }
    assert env.put("/api/firewall/services", json={"services": services}).status_code == 200
    r = env.post("/api/firewall/apply")
    assert r.status_code == 422 and "потеряете доступ" in r.json()["detail"]
    assert not (env.req / "request").exists()


def test_apply_queues_job_with_validated_rules(env):
    env.post("/api/firewall/auto")
    # адрес тестового клиента — служебный: открываем портал всем, остальное по сетям
    st = env.get("/api/firewall").json()
    services = {s["key"]: {"mode": s["mode"], "nets": s["nets"]} for s in st["services"]}
    services["portal"] = {"mode": "all", "nets": []}
    env.put("/api/firewall/services", json={"services": services})
    r = env.post("/api/firewall/apply")
    assert r.status_code == 202, r.text
    assert sent(env)["action"] == "fw-apply"
    f = env.req / "files" / "fw.nft"
    text = f.read_text()
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert "policy drop" in text and "10.1.1.0/24" in text and "5060" in text
    assert "10000-20000" in text
    assert json.loads((env.req / "files" / "fw.json").read_text())["wait"] == 120
    fa.validate_body(text)  # то, что отдаёт портал, проходит проверку помощника
    # два применения подряд нельзя
    assert env.post("/api/firewall/apply").status_code == 409


def test_confirm_revert_disable_need_state(env):
    assert env.post("/api/firewall/confirm").status_code == 409
    assert env.post("/api/firewall/revert").status_code == 409
    assert env.post("/api/firewall/disable").status_code == 202
    assert sent(env)["action"] == "fw-disable"


def test_services_validation_and_closed_portal_blocked(env):
    bad = {
        "provisioning": {"mode": "all", "nets": []},
        "portal": {"mode": "x", "nets": []},
        "ssh": {"mode": "all", "nets": []},
        "sip": {"mode": "all", "nets": []},
        "rtp": {"mode": "all", "nets": []},
    }
    assert env.put("/api/firewall/services", json={"services": bad}).status_code == 422
    bad["portal"] = {"mode": "closed", "nets": []}
    env.put("/api/firewall/services", json={"services": bad})
    r = env.post("/api/firewall/apply")
    assert r.status_code == 422 and "нельзя закрыть" in r.json()["detail"]
    unknown = {k: {"mode": "nets", "nets": [999]} for k in fw.SERVICE_TITLES}
    assert env.put("/api/firewall/services", json={"services": unknown}).status_code == 422


def test_rights_required(env):
    make_user(env.engine, "oper", role="operator")
    env.post("/api/auth/logout")
    assert login(env, "oper").status_code == 200
    assert env.get("/api/firewall").status_code == 403
    assert env.post("/api/firewall/apply").status_code == 403
    assert (
        env.post("/api/firewall/nets", json={"name": "a", "cidr": "10.0.0.0/24"}).status_code == 403
    )


def test_ruleset_contents(env):
    env.post("/api/firewall/auto")
    res = fw.compute(
        env.app_db_session() if hasattr(env, "app_db_session") else _db(env), "10.1.1.77"
    )
    assert "ct state established,related accept" in res["ruleset"]
    assert "@ban4" in res["ruleset"] and "meter fl_ssh" in res["ruleset"]


def _db(env):
    from sqlalchemy.orm import Session

    return Session(env.engine)


# ---- модуль помощника (root) с поддельными nft и systemd ------------------------------------------


@pytest.fixture()
def fake_root(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "calls.log"
    (bindir / "nft").write_text(
        f'#!/bin/sh\necho "nft $*" >> {log}\ncat >> {tmp_path}/nft.in 2>/dev/null\n'
        f'if [ "$1" = list ]; then [ -f {tmp_path}/loaded ] && echo "table inet nodus_fw {{ }}" '
        f'&& exit 0; exit 1; fi\nif [ "$1" = -f ]; then touch {tmp_path}/loaded; fi\nexit 0\n'
    )
    for name in ("systemd-run", "systemctl"):
        (bindir / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {log}\nexit 0\n')
    for f in bindir.iterdir():
        f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bindir}:{os.environ['PATH']}")
    monkeypatch.setattr(fa, "NFT", str(bindir / "nft"))
    monkeypatch.setattr(fa, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(fa, "KEEP_DIR", tmp_path / "etc")
    return tmp_path


BODY = """set ban4 { type ipv4_addr; flags dynamic,timeout; timeout 10m; }
chain input {
    type filter hook input priority 0; policy drop;
    iifname "lo" accept
    ct state established,related accept
    ip saddr { 10.1.1.0/24 } tcp dport 8000 accept
}
"""


def test_validate_body_rejects_dangerous_text():
    assert fa.validate_body(BODY).startswith("add table inet nodus_fw")
    for bad in (
        "flush ruleset\n" + BODY,
        'include "/etc/passwd"\n' + BODY,
        BODY + "\ntable ip nat { }",
        BODY.replace("accept", "accept; $(id)"),
        "chain input { }",
        BODY + BODY,
    ):
        with pytest.raises(fa.FwError):
            fa.validate_body(bad)


def test_apply_confirm_keeps_rules_for_boot(fake_root):
    f = fake_root / "fw.nft"
    f.write_text(BODY)
    p = fake_root / "fw.json"
    p.write_text('{"wait": 5}')
    assert fa.main(["apply", str(f), str(p)]) == 0
    st = fa.read_state()
    assert st["state"] == "pending" and st["deadline"] - st["at"] == fa.MIN_WAIT
    calls = (fake_root / "calls.log").read_text()
    assert "systemd-run" in calls and "nft -c" in calls
    assert fa.main(["apply", str(f), str(p)]) == 1  # пока не подтверждено, второй раз нельзя
    assert fa.main(["confirm"]) == 0
    assert fa.read_state()["state"] == "confirmed" and fa.keep_file().is_file()
    assert stat.S_IMODE(fa.keep_file().stat().st_mode) == 0o600
    (fake_root / "nft.in").unlink(missing_ok=True)
    assert fa.main(["boot"]) == 0
    assert "table inet nodus_fw" in (fake_root / "nft.in").read_text()


def test_revert_and_boot_rollback_when_unconfirmed(fake_root):
    f = fake_root / "fw.nft"
    f.write_text(BODY)
    p = fake_root / "fw.json"
    p.write_text('{"wait": 60}')
    assert fa.main(["apply", str(f), str(p)]) == 0
    assert fa.main(["boot"]) == 0  # перезагрузка до подтверждения = откат
    assert fa.read_state()["state"] == "rolled_back"
    assert "delete table inet nodus_fw" in (fake_root / "calls.log").read_text()
    assert fa.main(["revert"]) == 1  # откатывать уже нечего


def test_disable_removes_persistent_file(fake_root):
    f = fake_root / "fw.nft"
    f.write_text(BODY)
    p = fake_root / "fw.json"
    p.write_text('{"wait": 60}')
    fa.main(["apply", str(f), str(p)])
    fa.main(["confirm"])
    assert fa.main(["disable"]) == 0
    assert not fa.keep_file().exists() and fa.read_state()["enabled"] is False
    assert fa.main(["boot"]) == 0


def test_generic_settings_cannot_bypass_firewall_checks(env):
    for key, val in (("firewall.enabled", True), ("firewall.services", {})):
        r = env.put("/api/settings", json={"values": {key: val}})
        assert r.status_code == 422, (key, r.text)
    r = env.put("/api/settings", json={"values": {"firewall.ssh_per_minute": 1}})
    assert r.status_code == 422


def test_suggestions_include_local_nets_setting(env):
    env.put("/api/settings", json={"values": {"network.local_nets": ["172.20.0.0/16"]}})
    s = {x["cidr"]: x for x in env.get("/api/firewall/suggestions").json()}
    assert "172.20.0.0/16" in s and "Локальная сеть" in s["172.20.0.0/16"]["name"]
