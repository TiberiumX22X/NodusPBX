# ruff: noqa: S603, S607
import json
import stat
import subprocess
import time
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from nodus import asterisk_versions as av
from nodus import ha
from nodus import peer_channel as pc
from tests.helpers import login_admin, make_user

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "deploy" / "peer-gate.sh"


def script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture()
def env(tmp_path, monkeypatch):
    class E:
        pass

    e = E()
    e.tmp = tmp_path
    e.key, e.auth = tmp_path / "etc" / "peer.key", tmp_path / "ssh" / "authorized_keys"
    e.result, e.req = tmp_path / "run" / "peer.json", tmp_path / "req"
    e.st = tmp_path / "state"
    (e.req / "files").mkdir(parents=True)
    e.st.mkdir()
    e.ha_conf = tmp_path / "ha.conf"
    for k, v in (
        ("NODUS_PEER_KEY", e.key),
        ("NODUS_PEER_AUTH", e.auth),
        ("NODUS_PEER_RESULT", e.result),
        ("NODUS_PEER_KNOWN", tmp_path / "known"),
        ("NODUS_PEER_GATE", "/opt/nodus/app/deploy/peer-gate.sh"),
        ("NODUS_APPLY_DIR", e.req),
        ("NODUS_APPLY_STATE", e.st / "status.json"),
        ("NODUS_AST_OPT", tmp_path / "opt"),
        ("NODUS_OS_STATE", e.st),
        ("NODUS_HA_CONF", e.ha_conf),
        ("NODUS_HA_STATUS", tmp_path / "ha-status.json"),
    ):
        monkeypatch.setenv(k, str(v))
    return e


def test_generated_pair_is_usable_ed25519_with_marker():
    d = pc.generate_pair()
    assert d["private"].startswith("-----BEGIN OPENSSH PRIVATE KEY-----")
    assert d["public"].startswith("ssh-ed25519 ") and d["public"].endswith(" nodus-peer")
    assert pc.generate_pair()["public"] != d["public"]


def test_install_writes_restricted_line_and_keeps_other_keys(env):
    env.auth.parent.mkdir(parents=True)
    env.auth.write_text("ssh-rsa AAAA admin@laptop\n")
    secret = json.dumps(pc.generate_pair())
    assert pc.install(secret, "10.0.0.2") == "on"
    lines = env.auth.read_text().splitlines()
    assert lines[0] == "ssh-rsa AAAA admin@laptop" and len(lines) == 2
    assert lines[1].startswith(
        'command="/opt/nodus/app/deploy/peer-gate.sh",restrict,from="10.0.0.2" ssh-ed25519 '
    )
    assert stat.S_IMODE(env.key.stat().st_mode) == 0o600
    assert stat.S_IMODE(env.auth.stat().st_mode) == 0o600
    pc.install(secret, "10.0.0.2")  # повтор ничего не дублирует
    assert len(env.auth.read_text().splitlines()) == 2
    pc.install(secret, "10.0.0.9")  # адрес соседа сменился
    assert 'from="10.0.0.9"' in env.auth.read_text() and "10.0.0.2" not in env.auth.read_text()
    assert pc.install(None, "10.0.0.2") == "off"
    assert env.auth.read_text() == "ssh-rsa AAAA admin@laptop\n" and not env.key.exists()


@pytest.mark.parametrize("addr", ['10.0.0.2" x', "a b", "", "10.0.0.2;id"])
def test_install_rejects_bad_peer_address(env, addr):
    with pytest.raises(pc.PeerError):
        pc.install(json.dumps(pc.generate_pair()), addr)
    assert not env.auth.exists()


def test_install_rejects_tampered_public_key(env):
    d = pc.generate_pair()
    d["public"] = 'ssh-ed25519 AAAA nodus-peer"\nssh-rsa AAAA evil'
    with pytest.raises(pc.PeerError):
        pc.install(json.dumps(d), "10.0.0.2")


def test_gate_accepts_only_list(env, tmp_path):
    (tmp_path / "app" / "server").mkdir(parents=True, exist_ok=True)
    py = script(tmp_path / "py", 'echo "py $@"\n')
    good = [
        "status",
        "request build 22.10.1",
        "request prepare 22.10.1",
        "request drop 22.5.2",
        "request confirm",
        "request revert",
        "request follow",
    ]
    bad = [
        "request follow now",
        "request follow;id",
        "request rejoin",
        "request follow --yes-wipe",
        "",
        "bash",
        "status; id",
        "request build 22.10.1 && id",
        "request build 21.1.1",
        "request build 22.10",
        "request switch 22.10.1",
        "request confirm now",
        "status\nid",
        "request build $(id)",
        "rsync --server -vlogDtpre.iLsfxC . /",
    ]
    for cmd in good:
        r = subprocess.run(
            ["bash", str(GATE)],
            env={
                "SSH_ORIGINAL_COMMAND": cmd,
                "PATH": "/usr/bin:/bin",
                "NODUS_PEER_PY": str(py),
                "NODUS_PREFIX": str(tmp_path),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        assert r.returncode == 0 and r.stdout.strip() == f"py -m nodus.peer_channel gate {cmd}", cmd
    for cmd in bad:
        r = subprocess.run(
            ["bash", str(GATE)],
            env={
                "SSH_ORIGINAL_COMMAND": cmd,
                "PATH": "/usr/bin:/bin",
                "NODUS_PEER_PY": str(py),
                "NODUS_PREFIX": str(tmp_path),
            },
            capture_output=True,
            text=True,
            check=False,
        )
        assert r.returncode == 2 and not r.stdout, repr(cmd)


def test_gate_python_side_checks_again(env):
    assert pc.gate("bash -c id") == 2
    assert pc.gate("request build 22.9.0") == 1  # заблокированная версия
    assert pc.gate("request build 22.10.1") == 0
    assert json.loads((env.req / "request").read_text()) == {
        "action": "ast-build",
        "ver": "22.10.1",
        "src": "download",
    }
    assert pc.gate("request revert") == 1  # другая операция ещё в очереди


def test_gate_status_shape(env, capsys):
    assert pc.gate("status") == 0
    d = json.loads(capsys.readouterr().out)
    assert {"running", "installed", "build", "switch", "job", "helper"} <= set(d)


def test_ask_uses_restricted_ssh_and_rejects_foreign_commands(env, tmp_path, monkeypatch):
    mark = tmp_path / "mark"
    ssh = script(tmp_path / "fakessh", f'echo "$@" >> {mark}\necho \'{{"ok": 1}}\'\n')
    monkeypatch.setenv("NODUS_PEER_SSH", str(ssh))
    with pytest.raises(pc.PeerError, match="не включён"):
        pc.ask("10.0.0.2", "status")
    env.key.parent.mkdir(parents=True)
    env.key.write_text("k")
    assert pc.ask("10.0.0.2", "request build 22.10.1") == '{"ok": 1}'
    line = mark.read_text()
    for opt in (
        "IdentitiesOnly=yes",
        "BatchMode=yes",
        "ConnectTimeout=5",
        "root@10.0.0.2",
        "request build 22.10.1",
    ):
        assert opt in line
    for bad in ("bash", "status; id", "request build x"):
        with pytest.raises(pc.PeerError, match="не из списка"):
            pc.ask("10.0.0.2", bad)


def test_poll_writes_result_and_reports_errors(env, tmp_path, monkeypatch):
    env.key.parent.mkdir(parents=True)
    env.key.write_text("k")
    ssh = script(tmp_path / "ok", 'echo \'{"running": "22.5.2"}\'\n')
    monkeypatch.setenv("NODUS_PEER_SSH", str(ssh))
    r = pc.poll("10.0.0.2")
    assert r["ok"] and pc.read_peer()["data"] == {"running": "22.5.2"}
    script(tmp_path / "bad", 'echo "Permission denied (publickey)" >&2\nexit 255\n')
    monkeypatch.setenv("NODUS_PEER_SSH", str(tmp_path / "bad"))
    r = pc.poll("10.0.0.2")
    assert not r["ok"] and "Permission denied" in r["error"]
    assert pc.read_peer()["ok"] is False


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def set_ha(env, role="primary"):
    env.ha_conf.write_text("x")
    (env.tmp / "ha-status.json").write_text(
        json.dumps({"at": int(time.time()), "local": role, "peer_address": "10.0.0.2"})
    )


def test_channel_api_primary_only_and_secret_stored_encrypted(admin, env):
    r = admin.post("/api/maintenance/asterisk/pair/channel", json={"enabled": True})
    assert r.status_code == 409 and "не настроена" in r.json()["detail"]
    set_ha(env, "standby")
    r = admin.post("/api/maintenance/asterisk/pair/channel", json={"enabled": True})
    assert r.status_code == 409 and "главном" in r.json()["detail"]
    set_ha(env, "primary")
    r = admin.post("/api/maintenance/asterisk/pair/channel", json={"enabled": True})
    assert r.status_code == 200 and r.json()["enabled"] is True
    with Session(admin.engine) as db:
        from nodus.models import StationSecret

        row = db.query(StationSecret).filter_by(key=pc.STORE_KEY).one()
        assert "PRIVATE KEY" not in row.value_enc and "ssh-ed25519" not in row.value_enc
    first = pc.pair_overview  # noqa: F841
    r = admin.post("/api/maintenance/asterisk/pair/channel", json={"enabled": False})
    assert r.json()["enabled"] is False


def test_peer_commands_need_channel_and_fresh_answer(admin, env):
    def cmd(c, v=""):
        return admin.post("/api/maintenance/asterisk/pair/peer", json={"command": c, "version": v})

    assert cmd("build", "22.10.1").status_code == 409  # пара не настроена
    set_ha(env)
    assert cmd("build", "22.10.1").status_code == 409  # канал не включён
    admin.post("/api/maintenance/asterisk/pair/channel", json={"enabled": True})
    assert "не отвечает" in cmd("build", "22.10.1").json()["detail"]
    env.result.parent.mkdir(parents=True, exist_ok=True)
    env.result.write_text(json.dumps({"at": int(time.time()), "ok": True, "data": {}}))
    assert cmd("build", "22.9.0").status_code == 409  # блок-лист
    assert cmd("rm", "22.10.1").status_code == 422
    assert cmd("build", "22.10.1").status_code == 202
    assert json.loads((env.req / "request").read_text()) == {
        "action": "peer-ast",
        "pcmd": "build_22.10.1",
    }
    (env.req / "request").unlink()
    assert cmd("confirm").status_code == 202
    assert json.loads((env.req / "request").read_text())["pcmd"] == "confirm"


def test_single_node_switch_message_points_to_pair(env):
    env.ha_conf.write_text("x")
    with pytest.raises(av.VersionError, match="Пара узлов"):
        av._switch_guard()


def test_ha_check_starts_peer_tick_at_most_every_ten_seconds(monkeypatch, tmp_path):
    from tests.test_ha import node

    n = node("standby", "primary", state=str(tmp_path / "state.json"))
    saved: dict = {}
    n._state = lambda: saved
    n._save_state = lambda st: saved.update(st)
    calls = []
    monkeypatch.setattr(ha.subprocess, "Popen", lambda *a, **k: calls.append(a[0]))
    n.maybe_peer_tick()
    n.maybe_peer_tick()
    assert len(calls) == 1 and calls[0][-2:] == ["nodus.peer_channel", "tick"]
    n.clock.t += 11
    n.maybe_peer_tick()
    assert len(calls) == 2


def set_status(env, local, peer=None):
    (env.tmp / "ha-status.json").write_text(
        json.dumps(
            {"at": int(time.time()), "local": local, "peer": peer, "peer_address": "10.0.0.2"}
        )
    )


def test_gate_follow_refused_on_primary_and_queued_otherwise(env, monkeypatch):
    monkeypatch.setattr(pc, "local_pg_state", lambda: "primary")
    set_status(env, "down")  # файл состояния не важен: решает сама база
    assert pc.gate("request follow") == 1  # живой главный не станет резервным по просьбе соседа
    assert not (env.req / "request").exists()
    monkeypatch.setattr(pc, "local_pg_state", lambda: "down")
    set_status(env, "primary")  # устаревший файл остановленного узла
    assert pc.gate("request follow") == 0
    assert json.loads((env.req / "request").read_text()) == {"action": "ha-follow"}


def test_follow_peer_api(admin, env, monkeypatch):
    from nodus.routers import ha_setup

    monkeypatch.setattr(ha_setup, "load_conf", lambda: object())

    def call():
        return admin.post("/api/nodes/ha/follow-peer")

    set_ha(env, "primary")
    admin.post("/api/maintenance/asterisk/pair/channel", json={"enabled": True})
    env.result.parent.mkdir(parents=True, exist_ok=True)
    env.result.write_text(json.dumps({"at": int(time.time()), "ok": True, "data": {}}))
    set_status(env, "primary", "standby")
    assert "остановлен" in call().json()["detail"]  # сосед уже резервный
    set_status(env, "primary", "primary")
    assert call().status_code == 409
    set_status(env, "standby", "down")
    assert call().status_code == 409  # просит только главный
    set_status(env, "primary", "down")
    assert call().status_code == 202
    assert json.loads((env.req / "request").read_text()) == {"action": "peer-ast", "pcmd": "follow"}
