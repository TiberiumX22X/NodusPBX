import json
import time

import pytest

from nodus import os_service as osv
from tests.helpers import login, login_admin, make_user

NET = {"interface": "eth0", "address": "10.1.1.20", "prefix": 24, "gateway": "10.1.1.1",
       "dns": ["10.1.1.2"], "confirm": True}  # fmt: skip


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp_path / "st" / "status.json"))
    monkeypatch.setenv("NODUS_HA_STATUS", str(tmp_path / "ha.json"))
    (tmp_path / "st").mkdir()
    monkeypatch.setattr(osv, "interfaces", lambda: [
        {"name": "eth0", "mac": "aa", "state": "UP",
         "addresses": [{"address": "10.1.1.10", "prefix": 24}]}])  # fmt: skip
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.tmp = req, tmp_path
    return client


def sent(env):
    return json.loads((env.req / "request").read_text())


def params(env):
    return json.loads((env.req / "files" / "os.json").read_text())


def test_state_has_sections(env):
    d = env.get("/api/os").json()
    assert d["rollback_seconds"] == 120 and d["ha"] is False and d["change"] is None
    assert d["interfaces"][0]["name"] == "eth0"


def test_change_endpoint_is_light(env):
    d = env.get("/api/os/change").json()
    assert d["change"] is None and "job" in d


def test_vip_saved_without_activation(env):
    r = env.post("/api/os/vip", json={"interface": "eth0", "address": "10.1.1.50", "prefix": 24})
    assert r.status_code == 202, r.text
    assert sent(env)["action"] == "vip-save"
    assert sent(env)["vip"]["address"] == "10.1.1.50"


def test_vip_activation_needs_explicit_confirmation(env):
    r = env.post("/api/os/vip/activate", json={})
    assert r.status_code == 409
    assert not (env.req / "request").exists()
    r = env.post("/api/os/vip/activate", json={"confirm": True})
    assert r.status_code == 202, r.text
    assert sent(env)["action"] == "vip-activate"
    assert sent(env)["vip"] == {"confirm": True, "wait": 120}


def test_vip_rejects_bad_input_and_unknown_action(env):
    for bad in ({"address": "224.0.0.1"}, {"interface": "lo"}, {"interface": "eth9"}):
        r = env.post("/api/os/vip", json={"interface": "eth0", "address": "10.1.1.50",
                                         "prefix": 24} | bad)
        assert r.status_code == 422
    assert env.post("/api/os/vip/reboot", json={}).status_code == 404
    assert not (env.req / "request").exists()


def test_vip_blocks_main_network_and_ha_creation(env):
    (env.tmp / "st" / "vip.json").write_text(json.dumps({
        "active": {"address": "10.1.1.50", "interface": "eth0", "prefix": 24}}))
    assert env.get("/api/os").json()["vip"]["active"]["address"] == "10.1.1.50"
    assert env.post("/api/os/network", json=NET).status_code == 409
    r = env.post("/api/nodes/ha/create", json={"node_name": "one",
                 "self_address": "10.1.1.10", "peer_address": "10.1.1.11",
                 "vip": "10.1.1.51", "interface": "eth0"})
    assert r.status_code == 409, r.text
    assert not (env.req / "request").exists()


def test_network_change_queues_job_with_params(env):
    r = env.post("/api/os/network", json=NET)
    assert r.status_code == 202, r.text
    assert sent(env)["action"] == "os-network"
    p = params(env)
    assert p["address"] == "10.1.1.20" and p["wait"] == 120 and p["dns"] == ["10.1.1.2"]
    assert oct((env.req / "files" / "os.json").stat().st_mode & 0o777) == "0o600"


def test_address_change_needs_confirmation_flag(env):
    r = env.post("/api/os/network", json=NET | {"confirm": False})
    assert r.status_code == 409 and "Всё работает" in r.json()["detail"]
    assert not (env.req / "request").exists()
    # тот же адрес (меняется только DNS) — подтверждение не требуется
    r = env.post("/api/os/network", json=NET | {"address": "10.1.1.10", "confirm": False})
    assert r.status_code == 202


@pytest.mark.parametrize("over", [
    {"gateway": "10.2.2.1"}, {"address": "10.1.1.0"}, {"address": "127.0.0.1"},
    {"gateway": "10.1.1.20"}, {"interface": "eth9"}, {"dns": ["x"]}, {"address": "300.1.1.1"},
    {"dns": ["1.1.1.1", "1.1.1.2", "1.1.1.3", "1.1.1.4"]},
])  # fmt: skip
def test_network_rejects_bad_params(env, over):
    r = env.post("/api/os/network", json=NET | over)
    assert r.status_code == 422
    assert not (env.req / "request").exists()


def test_network_refused_in_ha_pair(env):
    (env.tmp / "ha.json").write_text(json.dumps({"local": "primary", "peer": "b"}))
    r = env.post("/api/os/network", json=NET)
    assert r.status_code == 409 and "пар" in r.json()["detail"]


def test_second_change_refused_while_pending(env):
    (env.tmp / "st" / "netchange.json").write_text(
        json.dumps({"state": "pending", "deadline": int(time.time()) + 60})
    )
    assert env.post("/api/os/network", json=NET).status_code == 409
    ch = env.get("/api/os").json()["change"]
    assert ch["state"] == "pending" and 0 < ch["seconds_left"] <= 60


def test_confirm_moves_sip_bind_and_queues(env):
    env.put("/api/settings", json={"values": {"network.sip_bind": "10.1.1.10"}})
    (env.tmp / "st" / "netchange.json").write_text(json.dumps(
        {"state": "pending", "deadline": int(time.time()) + 60, "old_address": "10.1.1.10",
         "new": {"address": "10.1.1.20"}}))  # fmt: skip
    r = env.post("/api/os/confirm")
    assert r.status_code == 200 and sent(env)["action"] == "os-confirm"
    got = {s["key"]: s["value"] for s in env.get("/api/settings").json()}
    assert got["network.sip_bind"] == "10.1.1.20"


def test_confirm_and_revert_need_pending(env):
    assert env.post("/api/os/confirm").status_code == 409
    assert env.post("/api/os/revert").status_code == 409


def test_revert_queues_job(env):
    (env.tmp / "st" / "netchange.json").write_text(json.dumps({"state": "pending"}))
    assert env.post("/api/os/revert").status_code == 200
    assert sent(env)["action"] == "os-revert"


def test_system_settings_queue_and_sync_station_timezone(env):
    r = env.post("/api/os/system", json={"timezone": "Europe/Moscow", "hostname": "pbx1",
                                         "ntp_servers": ["ntp.example.ru"]})  # fmt: skip
    assert r.status_code == 202 and sent(env)["action"] == "os-system"
    assert params(env) == {"timezone": "Europe/Moscow", "hostname": "pbx1",
                           "ntp_servers": ["ntp.example.ru"]}  # fmt: skip
    got = {s["key"]: s["value"] for s in env.get("/api/settings").json()}
    assert got["station.timezone"] == "Europe/Moscow"


@pytest.mark.parametrize("body", [
    {}, {"timezone": "Mars/Base"}, {"hostname": "Bad_Name"}, {"hostname": "-x"},
    {"ntp_servers": ["a;b"]}, {"ntp_servers": ["a", "b", "c", "d", "e"]},
])  # fmt: skip
def test_system_rejects_bad(env, body):
    assert env.post("/api/os/system", json=body).status_code == 422


def test_rollback_seconds_bounds(env):
    r = env.put("/api/settings", json={"values": {"os.rollback_seconds": 5}})
    assert r.status_code == 422


def test_permission_required(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    assert client.get("/api/os").status_code in (401, 403)
    assert client.post("/api/os/confirm").status_code in (401, 403)
    assert client.post("/api/os/vip", json={"interface": "eth0", "address": "10.1.1.50",
                                          "prefix": 24}).status_code in (401, 403)
    assert client.post("/api/os/vip/activate", json={"confirm": True}).status_code in (401, 403)
