import json

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import archive_service as arc
from nodus import mount_params as mp
from tests.helpers import login_admin, make_user


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp_path / "st.json"))
    monkeypatch.setenv("NODUS_ARCHIVE_MOUNT", str(tmp_path / "nas"))
    (tmp_path / "nas").mkdir()
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.tmp = req, tmp_path
    monkeypatch.setattr(arc, "_last_mount_request", 0.0)
    return client


def put_settings(c, **kw):
    r = c.put("/api/settings", json={"values": {f"archive.{k}": v for k, v in kw.items()}})
    assert r.status_code == 200, r.text


def test_mount_params_smb_and_nfs():
    typ, line, cred = mp.build(
        {"type": "smb", "host": "nas.local", "share": "pbx/rec", "user": "DOM\\svc", "password": "p,w"},
        "/etc/nodus/archive.cred", "/mnt/nodus-archive")  # fmt: skip
    assert typ == "smb" and line.startswith(
        "//nas.local/pbx/rec /mnt/nodus-archive cifs credentials="
    )
    assert "nofail" in line and cred == "username=DOM\\svc\npassword=p,w\n"
    typ, line, cred = mp.build(
        {"type": "nfs", "host": "10.0.0.5", "share": "/volume1/pbx"}, "x", "/mnt/a"
    )
    assert line.startswith("10.0.0.5:/volume1/pbx /mnt/a nfs ") and cred is None


@pytest.mark.parametrize("bad", [
    {"type": "smb", "host": "a b", "share": "s", "user": "u"},
    {"type": "smb", "host": "nas", "share": "s s", "user": "u"},
    {"type": "smb", "host": "nas", "share": "../x", "user": "u"},
    {"type": "smb", "host": "nas", "share": "s", "user": "u;rm"},
    {"type": "smb", "host": "nas", "share": "s", "user": "u", "password": "a\nb"},
    {"type": "nfs", "host": "nas", "share": "rel/path"},
    {"type": "nfs", "host": "-oevil", "share": "/a"},
    {"type": "cifs", "host": "nas", "share": "s"},
])  # fmt: skip
def test_mount_params_reject(bad):
    with pytest.raises(mp.ParamError):
        mp.build(bad, "/c", "/mnt/a")


def test_settings_validation_for_smb(env):
    put_settings(env, mode="smb", host="nas.local", share="pbx", user="svc")
    r = env.put("/api/settings", json={"values": {"archive.enabled": True, "archive.user": ""}})
    assert r.status_code == 422
    r = env.put("/api/settings", json={"values": {"archive.share": "a b"}})
    assert r.status_code == 422


def test_password_is_encrypted_and_never_returned(env):
    assert env.put("/api/archive/password", json={"password": "s3cret"}).json() == {
        "has_password": True
    }
    assert env.get("/api/archive").json()["has_password"] is True
    assert "s3cret" not in env.get("/api/archive").text
    with env.engine.begin() as c:
        enc = c.execute(
            sa.text("SELECT value_enc FROM station_secrets WHERE key='archive.password'")
        ).scalar()
    assert "s3cret" not in enc
    assert env.put("/api/archive/password", json={"password": "a\nb"}).status_code == 422
    assert env.put("/api/archive/password", json={"password": ""}).json() == {"has_password": False}


def test_mount_request_carries_password_privately(env):
    assert env.post("/api/archive/mount").status_code == 409  # режим path
    put_settings(env, mode="smb", host="nas.local", share="pbx", user="svc")
    env.put("/api/archive/password", json={"password": "s3cret"})
    r = env.post("/api/archive/mount")
    assert r.status_code == 202, r.text
    assert json.loads((env.req / "request").read_text()) == {"action": "archive-mount"}
    f = env.req / "files" / "archive.json"
    d = json.loads(f.read_text())
    assert d == {
        "type": "smb",
        "host": "nas.local",
        "share": "pbx",
        "user": "svc",
        "password": "s3cret",
    }
    assert (f.stat().st_mode & 0o777) == 0o600


def test_mount_needs_complete_settings(env):
    put_settings(env, mode="nfs", host="", share="")
    assert env.post("/api/archive/mount").status_code == 422


def test_cycle_requests_mount_when_missing_then_works_when_mounted(env, monkeypatch):
    put_settings(env, mode="nfs", host="10.0.0.5", share="/volume1/pbx", enabled=True)
    with Session(env.engine) as db:
        out = arc.cycle(db)
    assert out["ok"] is False and "не подключено" in out["error"]
    assert (env.req / "request").exists()  # попросили подключить
    monkeypatch.setattr(arc, "is_mounted", lambda: True)
    with Session(env.engine) as db:
        out = arc.cycle(db)
    assert out["ok"] is True


def test_state_reports_mount(env):
    put_settings(env, mode="nfs", host="10.0.0.5", share="/volume1/pbx")
    s = env.get("/api/archive").json()
    assert s["mounted"] is False and s["helper"] is True and s["share"] == "/volume1/pbx"
