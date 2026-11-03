import pytest

from tests.helpers import login, login_admin, make_user
from tests.test_grandstream import set_setting


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def model(c, name="GRP2615", firmware="1.0.5.1"):
    r = c.post("/api/phone-models", json={"name": name, "firmware": firmware, "key_count": 4,
                                          "template_body": "x"})  # fmt: skip
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_overview_upload_orphans_and_switch(admin, tmp_path):
    set_setting(admin, "provisioning.firmware_dir", str(tmp_path / "fw"))
    m = model(admin)
    r = admin.get("/api/firmware").json()
    assert r["enabled"] is True and r["orphans"] == []
    row = next(x for x in r["models"] if x["id"] == m["id"])
    assert row["file"] is None and row["devices"] == 0
    up = admin.put(f"/api/phone-models/{m['id']}/firmware?name=grp.bin", content=b"BIN" * 100)
    assert up.status_code == 200
    (tmp_path / "fw" / "old.bin").write_bytes(b"zzz")
    r = admin.get("/api/firmware").json()
    f = next(x for x in r["models"] if x["id"] == m["id"])["file"]
    assert f["name"] == "grp.bin" and f["bytes"] == 300 and len(f["sha256"]) == 64
    assert r["orphans"] == [{"name": "old.bin", "bytes": 3}]
    assert admin.delete("/api/firmware/files/grp.bin").status_code == 409
    assert admin.delete("/api/firmware/files/a%20b").status_code == 422
    assert admin.delete("/api/firmware/files/old.bin").status_code == 200
    assert admin.get("/api/firmware").json()["orphans"] == []
    assert admin.put("/api/firmware/enabled", json={"enabled": False}).json() == {"enabled": False}
    assert admin.get("/api/firmware").json()["enabled"] is False


def test_firmware_needs_permission(client, fake_clock):
    make_user(client.engine, "ops", role="operator")
    login(client, "ops")
    assert client.get("/api/firmware").status_code == 403
