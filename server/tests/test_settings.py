import pytest

from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def values(c):
    return {s["key"]: s["value"] for s in c.get("/api/settings").json()}


def test_batch_is_atomic_and_audited(admin):
    r = admin.put(
        "/api/settings", json={"values": {"station.name": "Цех 1", "recordings.retention_days": 90}}
    )
    assert r.status_code == 200
    v = values(admin)
    assert v["station.name"] == "Цех 1" and v["recordings.retention_days"] == 90
    bad = admin.put(
        "/api/settings", json={"values": {"station.name": "Другое", "recordings.retention_days": 0}}
    )
    assert bad.status_code == 422
    assert values(admin)["station.name"] == "Цех 1"  # ничего не применилось
    log = admin.get("/api/audit", params={"action": "setting_changed"}).json()
    assert log["total"] == 2


def test_pools_cannot_exceed_total(admin):
    r = admin.put("/api/settings", json={"values": {"calls.max_concurrent": 120}})
    assert r.status_code == 422 and "Пулы" in r.json()["detail"]
    ok = admin.put(
        "/api/settings", json={"values": {"calls.max_concurrent": 200, "paging.sip_pool": 120}}
    )
    assert ok.status_code == 200


def test_timezone_and_choices(admin):
    assert (
        admin.put("/api/settings", json={"values": {"station.timezone": "Mars/Base"}}).status_code
        == 422
    )
    assert (
        admin.put(
            "/api/settings", json={"values": {"station.timezone": "Europe/Moscow"}}
        ).status_code
        == 200
    )
    assert (
        admin.put("/api/settings", json={"values": {"antifraud.mode": "panic"}}).status_code == 422
    )
    assert (
        admin.put("/api/settings", json={"values": {"antifraud.mode": "enforce"}}).status_code
        == 200
    )
    assert admin.put("/api/settings", json={"values": {"nope.key": 1}}).status_code == 404
    assert admin.put("/api/settings", json={"values": {"station.name": "   "}}).status_code == 422
