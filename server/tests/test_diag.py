import asyncio
import json
import subprocess

import pytest

from nodus import diag_service as ds
from nodus import maintenance_service as ms
from nodus.ami import Ami
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp_path / "st.json"))
    monkeypatch.setenv("NODUS_HA_STATUS", str(tmp_path / "ha.json"))
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.tmp = req, tmp_path
    return client


class FakeAmi:
    def __init__(self):
        self.commands = []

    async def connect(self):
        pass

    async def close(self):
        pass

    async def command(self, cmd):
        self.commands.append(cmd)
        return "line1\nline2"


def test_catalog_and_query_whitelist(env, monkeypatch):
    ami = FakeAmi()
    monkeypatch.setattr(ds, "ami_factory", lambda: ami)
    ids = {q["id"] for q in env.get("/api/maintenance/asterisk/queries").json()}
    assert {"version", "endpoints", "endpoint"} <= ids
    r = env.post("/api/maintenance/asterisk/query", json={"id": "endpoints"})
    assert r.status_code == 200 and r.json() == {"command": "pjsip show endpoints",
                                                  "output": "line1\nline2", "truncated": False}  # fmt: skip
    assert ami.commands == ["pjsip show endpoints"]
    r = env.post("/api/maintenance/asterisk/query", json={"id": "endpoint", "arg": "1001"})
    assert r.json()["command"] == "pjsip show endpoint 1001"


@pytest.mark.parametrize("body", [
    {"id": "core restart now"}, {"id": "endpoint", "arg": "1001; module unload"},
    {"id": "endpoint", "arg": ""}, {"id": "endpoint", "arg": "a b"}, {"id": "channel", "arg": "x\ny"},
    {"id": "version", "arg": "ignored"},
])  # fmt: skip
def test_query_rejects_free_commands(env, monkeypatch, body):
    ami = FakeAmi()
    monkeypatch.setattr(ds, "ami_factory", lambda: ami)
    r = env.post("/api/maintenance/asterisk/query", json=body)
    if body["id"] == "version":  # аргумент у запроса без аргумента просто игнорируется
        assert r.status_code == 200 and ami.commands == ["core show version"]
    else:
        assert r.status_code in (404, 422) and ami.commands == []


def test_query_without_asterisk(env, monkeypatch):
    from nodus.ami import AmiError

    class Down(FakeAmi):
        async def connect(self):
            raise AmiError("Нет связи с Asterisk")

    monkeypatch.setattr(ds, "ami_factory", lambda: Down())
    assert env.post("/api/maintenance/asterisk/query", json={"id": "version"}).status_code == 503


def test_query_needs_permission(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    assert client.post("/api/maintenance/asterisk/query", json={"id": "version"}).status_code in (
        401,
        403,
    )
    assert client.get("/api/maintenance/services").status_code in (401, 403)


def test_services_status(env, monkeypatch):
    def fake_run(cmd, **kw):
        unit = cmd[2]
        out = {"nodus.service": "LoadState=loaded\nActiveState=active\nSubState=running\n"
                                "ActiveEnterTimestamp=Mon 2026-10-05 10:00:00 +05\nNRestarts=2\nMainPID=123\n",
               "keepalived.service": "LoadState=not-found\nActiveState=inactive\n"}.get(unit, "")  # fmt: skip
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(ds.subprocess, "run", fake_run)
    r = env.get("/api/maintenance/services").json()
    by = {s["id"]: s for s in r["services"]}
    assert (
        by["nodus"]["active"] == "active"
        and by["nodus"]["restarts"] == 2
        and by["nodus"]["pid"] == 123
    )
    assert by["keepalived"]["available"] is False
    assert by["asterisk"]["available"] is False  # пустой ответ
    assert r["helper"] is True and r["ha_role"] is None


def test_restart_requests_helper_and_audits(env):
    r = env.post("/api/maintenance/services/asterisk/restart")
    assert r.status_code == 202, r.text
    assert json.loads((env.req / "request").read_text()) == {
        "action": "service-restart",
        "unit": "asterisk",
    }
    assert env.post("/api/maintenance/services/nodus/restart").status_code == 409  # занято
    (env.req / "request").unlink()
    assert env.post("/api/maintenance/services/sshd/restart").status_code == 404


def test_restart_work_services_blocked_on_standby(env):
    (env.tmp / "ha.json").write_text(json.dumps({"local": "standby", "peer": "primary"}))
    for k in ("nodus", "nodus-agi", "asterisk"):
        assert env.post(f"/api/maintenance/services/{k}/restart").status_code == 409
    assert env.post("/api/maintenance/services/keepalived/restart").status_code == 202


def test_ami_command_collects_multiline_output():
    async def run():
        async def handle(r, w):
            w.write(b"Asterisk Call Manager/9.0.0\r\n")
            while True:
                msg = {}
                while True:
                    line = (await r.readline()).decode().strip()
                    if not line:
                        break
                    k, _, v = line.partition(":")
                    msg[k.strip()] = v.strip()
                if not msg:
                    return
                aid = msg["ActionID"]
                if msg["Action"] == "Login":
                    w.write(f"Response: Success\r\nActionID: {aid}\r\n\r\n".encode())
                else:
                    w.write(f"Response: Success\r\nActionID: {aid}\r\nMessage: Command output follows\r\n"
                            f"Output: Endpoint:  1001\r\nOutput:   Contact: x\r\nOutput: \r\n\r\n".encode())  # fmt: skip
                await w.drain()

        srv = await asyncio.start_server(handle, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        ami = Ami("127.0.0.1", port, "s")
        await ami.connect()
        out = await ami.command("pjsip show endpoints")
        await ami.close()
        srv.close()
        return out

    out = asyncio.run(run())
    assert out.splitlines()[0] == "Endpoint:  1001" and out.splitlines()[1] == "  Contact: x"


def test_ms_import_still_works():
    assert ms.ami_factory is not None


def test_reboot_needs_confirmation_and_requests_helper(env):
    assert env.post("/api/maintenance/reboot", json={}).status_code == 422
    assert not (env.req / "request").exists()
    r = env.post("/api/maintenance/reboot", json={"confirm": True})
    assert r.status_code == 202, r.text
    assert json.loads((env.req / "request").read_text()) == {"action": "reboot"}
    assert env.post("/api/maintenance/reboot", json={"confirm": True}).status_code == 409
