from datetime import timedelta

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from nodus import clock
from nodus import readiness_service as rs
from nodus.models import (
    CallQueue,
    ConferenceRoom,
    DialDirection,
    InboundRoute,
    NotificationChannel,
    OutboundRoute,
    Schedule,
    Setting,
    TlsCertificate,
    Trunk,
)
from tests.helpers import login, make_user
from tests.test_numbering import mk_ext, mk_range

pytest_plugins = ("tests.test_numbering",)


def test_station_timezone_strict_diagnostic_keeps_normal_fallback(monkeypatch):
    from zoneinfo import ZoneInfoNotFoundError

    from nodus import stationtime

    monkeypatch.setattr(stationtime, "get_setting", lambda db, key: "Invalid/ReadinessZone")
    assert stationtime.station_tz(None).key == "UTC"
    with pytest.raises(ZoneInfoNotFoundError):
        stationtime.station_tz(None, strict=True)


@pytest.fixture(autouse=True)
def local_observations(monkeypatch):
    monkeypatch.setattr(
        rs.diag_service,
        "unit_status",
        lambda key: {"title": key, "available": True, "active": "active"},
    )
    monkeypatch.setattr(
        rs.disk_service,
        "status",
        lambda db: [
            {
                "code": "recordings",
                "name": "Записи",
                "available": True,
                "percent": 20,
                "level": None,
            }
        ],
    )
    monkeypatch.setattr(rs.apply_service, "status", lambda db: {"pending": False, "state": "ok"})
    monkeypatch.setattr(rs.sound_pack, "status", lambda db: {"installed": True, "linked": True})
    monkeypatch.setattr(rs.backup_service, "listing", lambda db: [])


def settings(client, **values):
    with Session(client.engine) as db:
        for key, value in values.items():
            row = db.scalar(select(Setting).where(Setting.key == key))
            assert row is not None, key
            row.value = value
        db.commit()


def checks(client, **params):
    response = client.get("/api/readiness", params=params)
    assert response.status_code == 200, response.text
    data = response.json()
    assert len({r["id"] for r in data["checks"]}) == len(data["checks"])
    assert sum(data["counts"].values()) == len(data["checks"])
    return {r["id"]: r for r in data["checks"]}


def test_endpoint_requires_node_permission(client, fake_clock):
    assert client.get("/api/readiness").status_code == 401
    make_user(client.engine, "operator", role="operator")
    login(client, "operator")
    assert client.get("/api/readiness").status_code == 403


def test_report_is_read_only_and_never_calls_effectful_services(admin, monkeypatch):
    from nodus import callplan

    effects = []

    def forbidden(*args, **kwargs):
        effects.append(True)
        raise AssertionError("must not execute")

    for module, name in [
        (callplan, "plan_internal"),
        (rs.apply_service, "submit"),
        (rs.backup_service, "create"),
        (rs.disk_service, "check"),
        (rs.disk_service, "autoclean"),
    ]:
        monkeypatch.setattr(module, name, forbidden)
    statements = []

    def observe(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.lstrip().upper())

    event.listen(admin.engine, "before_cursor_execute", observe)
    try:
        with Session(admin.engine) as db:
            db.execute(text("SET TRANSACTION READ ONLY"))
            result = rs.report(db, {"nodes.manage"})
        assert result["checked_at"] and result["limits"]
    finally:
        event.remove(admin.engine, "before_cursor_execute", observe)
    assert not effects
    assert not any(
        s.startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER")) for s in statements
    )


def test_unused_external_routes_are_not_errors(admin):
    rows = checks(admin)
    assert rows["outbound-trunks"]["status"] == "unused"
    assert rows["prefix-empty"]["status"] == "unused"
    assert rows["notifications"]["status"] == "unused"
    assert rows["database"]["status"] == "pass"


def test_number_collisions_and_range_gaps(admin):
    mk_range(admin)
    mk_ext(admin, "101")
    with Session(admin.engine) as db:
        db.add(ConferenceRoom(number="101", name="Занятый номер"))
        db.add(CallQueue(number="900", name="Вне диапазона"))
        db.commit()
    rows = checks(admin)
    assert rows["number-collisions"]["status"] == "error"
    assert "101" in str(rows["number-collisions"]["items"])
    assert rows["number-ranges"]["status"] == "warning"
    assert "900" in rows["number-ranges"]["items"]


def test_prefix_duplicates_overlap_and_empty_with_routes(admin):
    with Session(admin.engine) as db:
        trunk = Trunk(name="Линия", host="192.0.2.1")
        db.add(trunk)
        db.flush()
        db.add(OutboundRoute(prefix="8", trunk_id=trunk.id))
        rows = list(db.scalars(select(DialDirection).where(DialDirection.kind == "prefix")))
        rows[0].prefixes = ["8"]
        rows[1].prefixes = ["8", "810"]
        db.commit()
    rows = checks(admin)
    assert rows["prefix-duplicates"]["status"] == "error"
    assert rows["prefix-overlaps"]["status"] == "warning"
    assert rows["prefix-empty"]["status"] == "warning"


def test_backup_trunk_does_not_make_route_fail_if_primary_disabled(admin):
    with Session(admin.engine) as db:
        a, b = (
            Trunk(name="Основной", host="192.0.2.1", enabled=False),
            Trunk(name="Резерв", host="192.0.2.2"),
        )
        db.add_all([a, b])
        db.flush()
        db.add(OutboundRoute(prefix="8", trunk_id=a.id, backup_trunk_id=b.id))
        db.commit()
    assert checks(admin)["outbound-trunks"]["status"] == "warning"
    with Session(admin.engine) as db:
        for row in db.scalars(select(Trunk)):
            row.enabled = False
        db.commit()
    assert checks(admin)["outbound-trunks"]["status"] == "error"


def test_valid_schedule_destination_and_invalid_fallback(admin):
    mk_range(admin)
    e = mk_ext(admin, "101")
    with Session(admin.engine) as db:
        schedule = Schedule(name="День", main_type="extension", main_id=e["id"], alt_type="none")
        db.add(schedule)
        db.flush()
        db.add(InboundRoute(pattern="123", dest_type="schedule", dest_id=schedule.id))
        db.commit()
    assert checks(admin)["destinations"]["status"] == "pass"
    with Session(admin.engine) as db:
        db.add(
            CallQueue(
                name="Нет адресата", number="102", fallback_type="extension", fallback_id=999999
            )
        )
        db.commit()
    rows = checks(admin)
    assert rows["destinations"]["status"] == "error"
    assert rows["empty-groups"]["status"] == "warning"


def test_http_configuration_ports_networks_and_secret_redaction(admin):
    settings(
        admin,
        **{
            "provisioning.enabled": True,
            "provisioning.base_url": "https://user:SECRET@192.0.2.1:9999",
            "provisioning.http_port": 8000,
            "provisioning.sip_port": 5999,
            "provisioning.allowed_networks": ["0.0.0.0/0"],
        },
    )
    response = admin.get("/api/readiness")
    assert "SECRET" not in response.text and "user:" not in response.text
    row = next(r for r in response.json()["checks"] if r["id"] == "provisioning")
    assert row["status"] == "warning" and len(row["items"]) >= 4


def test_expired_tls_and_missing_key_are_not_exposed(admin):
    with Session(admin.engine) as db:
        row = db.get(TlsCertificate, 1)
        row.https_enabled, row.cert_pem, row.key_enc = (
            True,
            "PUBLIC-CERT-SENTINEL",
            "PRIVATE-KEY-SENTINEL",
        )
        row.not_after = clock.utcnow() - timedelta(days=1)
        db.commit()
    response = admin.get("/api/readiness")
    assert (
        "PUBLIC-CERT-SENTINEL" not in response.text and "PRIVATE-KEY-SENTINEL" not in response.text
    )
    assert next(r for r in response.json()["checks"] if r["id"] == "tls")["status"] == "error"


def test_backup_schedule_and_partial_failure(admin, monkeypatch):
    settings(admin, **{"backup.enabled": True, "backup.schedule": "daily", "backup.hour": 0})
    assert checks(admin)["backups"]["status"] == "warning"
    monkeypatch.setattr(
        rs.backup_service,
        "listing",
        lambda db: [{"kind": "auto", "size": 100, "created_at": clock.utcnow().isoformat()}],
    )
    assert checks(admin)["backups"]["status"] == "pass"

    def failed(db):
        raise OSError("PRIVATE-FILESYSTEM-SENTINEL")

    monkeypatch.setattr(rs.disk_service, "status", failed)
    response = admin.get("/api/readiness")
    assert "PRIVATE-FILESYSTEM-SENTINEL" not in response.text
    rows = {r["id"]: r for r in response.json()["checks"]}
    assert rows["disks"]["status"] == "unknown" and rows["backups"]["status"] == "pass"


def test_pending_apply_missing_voice_and_notification_error(admin, monkeypatch):
    settings(admin, **{"sounds.language": "ru"})
    monkeypatch.setattr(rs.sound_pack, "status", lambda db: {"installed": True, "linked": False})
    monkeypatch.setattr(rs.apply_service, "status", lambda db: {"pending": True, "state": "ok"})
    with Session(admin.engine) as db:
        db.add(
            NotificationChannel(
                name="Уведомления",
                kind="webhook",
                config={"url": "http://SECRET"},
                secret_encrypted="SECRET",
                last_error="SECRET",
            )
        )
        db.commit()
    rows = checks(admin)
    assert all(rows[k]["status"] == "warning" for k in ("voices", "apply", "notifications"))
    assert "SECRET" not in str(rows)


def test_control_numbers_validation_and_no_calls(admin):
    assert admin.get("/api/readiness?caller=101").status_code == 422
    assert admin.get("/api/readiness?caller=101&dialled=abc").status_code == 422
    mk_range(admin)
    mk_ext(admin, "101")
    mk_ext(admin, "102")
    rows = checks(admin, caller="101", dialled="102")
    assert rows["control-rights"]["status"] == "pass" and rows["control-route"]["status"] == "pass"


def test_links_respect_permissions_and_details_are_bounded(admin):
    with Session(admin.engine) as db:
        db.add_all(CallQueue(name=f"Очередь {i}", number=str(500 + i)) for i in range(22))
        db.commit()
    with Session(admin.engine) as db:
        report = rs.report(db, {"nodes.manage"})
    row = next(r for r in report["checks"] if r["id"] == "empty-groups")
    assert len(row["items"]) == 15 and row["omitted"] == 7 and row["href"] is None
    assert next(r for r in report["checks"] if r["id"] == "tls")["href"] == "#/certs"


def test_unavailable_service_does_not_claim_stopped(admin, monkeypatch):
    monkeypatch.setattr(
        rs.diag_service, "unit_status", lambda key: {"title": key, "available": False}
    )
    assert checks(admin)["unit-asterisk"]["status"] == "unknown"
