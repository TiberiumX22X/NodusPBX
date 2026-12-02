from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import clock, events_service, notify_service
from nodus.models import AuditLog, Event, NotificationChannel
from nodus.security import encrypt
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def events(engine):
    with Session(engine) as db:
        return list(db.scalars(sa.select(Event).order_by(Event.id)))


def test_emit_dedupes_and_escalates(client):
    with Session(client.engine) as db:
        a = events_service.emit(db, "t", "x", "один", level="warning", dedupe_key="k")
        a.notified_at = clock.utcnow()
        b = events_service.emit(db, "t", "x", "два", level="warning", dedupe_key="k")
        assert a.id == b.id and b.count == 2 and b.notified_at is not None
        events_service.emit(db, "t", "x", "три", level="error", dedupe_key="k")
        assert b.level == "error" and b.notified_at is None  # стало серьёзнее — сообщить снова
        c = events_service.emit(db, "t", "x", "другой ключ", dedupe_key="other")
        assert c.id != a.id
        with pytest.raises(ValueError):
            events_service.emit(db, "t", "x", "?", level="fatal")
        db.commit()


def test_resolve_then_new_event_is_separate(client):
    with Session(client.engine) as db:
        a = events_service.emit(db, "t", "x", "один", dedupe_key="k")
        assert events_service.resolve(db, "x", "k") == 1
        assert events_service.resolve(db, "x", "k") == 0
        b = events_service.emit(db, "t", "x", "снова", dedupe_key="k")
        assert b.id != a.id
        db.commit()


def test_purge_only_old_resolved(client):
    with Session(client.engine) as db:
        old = events_service.emit(db, "t", "old", "старое")
        events_service.emit(db, "t", "open", "открытое")
        events_service.resolve(db, "old")
        old.resolved_at = clock.utcnow() - timedelta(days=100)
        recent = events_service.emit(db, "t", "rec", "свежее")
        events_service.resolve(db, "rec")
        assert events_service.purge(db) == 1
        db.commit()
        assert {e.code for e in db.scalars(sa.select(Event))} == {"open", "rec"}
        assert recent.resolved_at is not None


def test_validate_config():
    v = notify_service.validate_config
    assert v("webhook", {"url": "http://10.0.0.5/hook"}) == {"url": "http://10.0.0.5/hook"}
    for bad in ({"url": "ftp://x"}, {"url": "http://"}, {}):
        with pytest.raises(notify_service.ChannelError):
            v("webhook", bad)
    ok = v("email", {"host": "mail.lan", "from": "pbx@lan.ru", "to": ["a@lan.ru"]})
    assert ok["port"] == 25 and ok["security"] == "none"
    for bad in (
        {"host": "", "from": "a@b", "to": ["a@b"]},
        {"host": "h", "from": "a@b", "to": []},
        {"host": "h", "from": "a@b", "to": ["bad"]},
        {"host": "h", "from": "a@b\nBcc: x@y", "to": ["a@b"]},
        {"host": "h", "from": "a@b", "to": ["a@b"], "security": "tls"},
        {"host": "h", "from": "a@b", "to": ["a@b"], "port": 70000},
    ):
        with pytest.raises(notify_service.ChannelError):
            v("email", bad)
    with pytest.raises(notify_service.ChannelError):
        v("sms", {})


def add_channel(db, name, **kw):
    ch = NotificationChannel(name=name, kind="webhook", config={"url": "http://x/"}, **kw)
    db.add(ch)
    db.flush()
    return ch


def test_dispatch_levels_retries_and_limit(client):
    sent: list[tuple[str, str]] = []
    broken = {"on": True}

    def ok(ch, ev, station):
        sent.append((ch.name, ev["code"]))

    def flaky(ch, ev, station):
        if broken["on"]:
            raise OSError("нет связи")
        sent.append((ch.name, ev["code"]))

    with Session(client.engine) as db:
        add_channel(db, "all", min_level="info")
        add_channel(db, "errors", min_level="error")
        events_service.emit(db, "t", "w", "предупреждение", level="warning")
        events_service.emit(db, "t", "e", "ошибка", level="error")
        db.commit()
        senders = {"webhook": ok}
        assert notify_service.dispatch(db, senders) == {"sent": 3, "failed": 0}
        assert sorted(sent) == [("all", "e"), ("all", "w"), ("errors", "e")]
        assert notify_service.dispatch(db, senders) == {"sent": 0, "failed": 0}  # не повторять

        events_service.emit(db, "t", "n", "новое", level="error")
        db.commit()
        sent.clear()
        out = notify_service.dispatch(db, {"webhook": flaky})
        assert out["failed"] == 2 and not sent
        ev = db.scalar(sa.select(Event).where(Event.code == "n"))
        assert ev.notified_at is None and ev.notify_attempts == 1
        ch = db.scalar(sa.select(NotificationChannel).where(NotificationChannel.name == "all"))
        assert "нет связи" in ch.last_error
        broken["on"] = False
        assert notify_service.dispatch(db, {"webhook": flaky})["sent"] == 2
        assert db.scalar(sa.select(Event.notified_at).where(Event.code == "n")) is not None
        assert ch.last_error is None


def test_dispatch_gives_up_and_skips_closed_acked_old(client):
    def bad(ch, ev, station):
        raise OSError("нет")

    with Session(client.engine) as db:
        add_channel(db, "c", min_level="info")
        a = events_service.emit(db, "t", "a", "A")
        events_service.emit(db, "t", "b", "B")
        events_service.resolve(db, "b")
        c = events_service.emit(db, "t", "c", "C")
        c.acknowledged_at = clock.utcnow()
        d = events_service.emit(db, "t", "d", "D")
        d.at = clock.utcnow() - timedelta(days=3)
        db.commit()
        for _ in range(notify_service.MAX_ATTEMPTS + 2):
            notify_service.dispatch(db, {"webhook": bad})
        assert a.notify_attempts == notify_service.MAX_ATTEMPTS
        assert c.notify_attempts == 0 and d.notify_attempts == 0


def test_dispatch_without_channels_does_nothing(client):
    with Session(client.engine) as db:
        events_service.emit(db, "t", "a", "A")
        db.commit()
        assert notify_service.dispatch(db) == {"sent": 0, "failed": 0}


def test_antifraud_lockout_and_trunk_create_events(client):
    make_user(client.engine, "petrov")
    for _ in range(5):
        login(client, "petrov", "bad-password-x")
    ev = [e for e in events(client.engine) if e.code == "account_locked"]
    assert len(ev) == 1 and ev[0].dedupe_key == "petrov" and ev[0].level == "warning"
    with Session(client.engine) as db:
        events_service.trunk_event(db, type("T", (), {"id": 7, "name": "Линия"})(), False, "нет")
        events_service.trunk_event(db, type("T", (), {"id": 7, "name": "Линия"})(), False, "нет")
        db.commit()
    t = [e for e in events(client.engine) if e.code == "trunk_down"]
    assert len(t) == 1 and t[0].count == 2 and t[0].level == "error"
    with Session(client.engine) as db:
        events_service.trunk_event(db, type("T", (), {"id": 7, "name": "Линия"})(), True, "ок")
        db.commit()
    assert [e.resolved_at is not None for e in events(client.engine) if e.code == "trunk_down"] == [
        True
    ]


def test_check_trunk_api_creates_and_resolves_event(admin, monkeypatch):
    r = admin.post("/api/trunks", json={"name": "Ростелеком", "host": "10.9.9.9"})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    from nodus.routers import routing

    monkeypatch.setattr(routing, "probe", lambda *a, **k: (False, "нет ответа"))
    admin.post(f"/api/trunks/{tid}/check")
    lst = admin.get("/api/events").json()
    assert lst["total"] == 1 and lst["items"][0]["code"] == "trunk_down"
    assert "Ростелеком" in lst["items"][0]["title"]
    monkeypatch.setattr(routing, "probe", lambda *a, **k: (True, "ответила"))
    admin.post(f"/api/trunks/{tid}/check")
    assert admin.get("/api/events").json()["total"] == 0
    assert admin.get("/api/events?status=resolved").json()["total"] == 1


def test_events_api_filters_summary_ack_resolve(admin):
    with Session(admin.engine) as db:
        events_service.emit(db, "ha", "a", "узел", level="error")
        events_service.emit(db, "auth", "b", "вход", level="warning")
        events_service.emit(db, "x", "c", "инфо", level="info")
        db.commit()
    assert admin.get("/api/events/summary").json() == {
        "open": 3,
        "error": 1,
        "warning": 1,
        "info": 1,
    }
    assert admin.get("/api/events?level=error").json()["total"] == 1
    assert admin.get("/api/events?source=auth").json()["items"][0]["code"] == "b"
    assert admin.get("/api/events?status=bogus").status_code == 422
    eid = admin.get("/api/events?level=error").json()["items"][0]["id"]
    assert admin.post(f"/api/events/{eid}/ack").json()["acknowledged"] is True
    assert admin.get("/api/events/summary").json()["error"] == 0  # подтверждённое не считается
    assert admin.post(f"/api/events/{eid}/resolve").json()["resolved"] is True
    assert admin.get("/api/events").json()["total"] == 2
    assert admin.post("/api/events/99999/ack").status_code == 404
    with Session(admin.engine) as db:
        acts = set(db.scalars(sa.select(AuditLog.action).where(AuditLog.action.like("event_%"))))
    assert acts == {"event_acknowledged", "event_resolved"}


def test_closed_problem_stays_closed_until_recovery(admin):
    with Session(admin.engine) as db:
        ev = events_service.emit(db, "phones", "phone_offline", "Нет связи",
                                 dedupe_key="7001", recovery_managed=True)
        eid = ev.id
        add_channel(db, "warnings")
        db.commit()
    assert admin.post(f"/api/events/{eid}/resolve").json()["resolved"] is True
    with Session(admin.engine) as db:
        repeat = events_service.emit(db, "phones", "phone_offline", "Нет связи 200 ч",
                                     dedupe_key="7001", recovery_managed=True)
        assert repeat.id == eid and repeat.resolved_at is not None
        db.commit()
        assert notify_service.dispatch(db) == {"sent": 0, "failed": 0}
    assert admin.get("/api/events").json()["total"] == 0
    assert admin.get("/api/events/summary").json()["open"] == 0
    with Session(admin.engine) as db:
        events_service.resolve(db, "phone_offline", "7001")
        new = events_service.emit(db, "phones", "phone_offline", "Снова нет связи",
                                  dedupe_key="7001", recovery_managed=True)
        assert new.id != eid
        db.commit()
    assert admin.get("/api/events").json()["total"] == 1


def test_suppression_migration_preserves_existing_events(fresh_db_url):
    from alembic import command

    from tests.conftest import alembic_config

    cfg = alembic_config(fresh_db_url)
    command.upgrade(cfg, "0066")
    engine = sa.create_engine(fresh_db_url)
    try:
        with engine.begin() as conn:
            conn.execute(sa.text(
                "INSERT INTO events (level, source, code, title, dedupe_key) VALUES "
                "('warning', 'phones', 'phone_offline', 'Нет связи', '7001'), "
                "('warning', 'system', 'unexpected_reboot', 'Перезагрузка', '')"
            ))
        command.upgrade(cfg, "0067")
        with Session(engine) as db:
            rows = {e.code: e for e in db.scalars(sa.select(Event))}
            assert rows["phone_offline"].recovery_managed
            assert not rows["unexpected_reboot"].recovery_managed
            assert not any(e.suppressed for e in rows.values())
            events_service.close(db, rows["phone_offline"])
            db.commit()
        command.downgrade(cfg, "0066")
        assert "suppressed" not in {c["name"] for c in sa.inspect(engine).get_columns("events")}
        with engine.connect() as conn:
            assert conn.scalar(sa.text("SELECT count(*) FROM events")) == 2
    finally:
        engine.dispose()


def test_channels_api_secret_never_returned_and_validation(admin):
    body = {"name": "Почта", "kind": "email", "min_level": "error", "secret": "p@ss-mail",
            "config": {"host": "mail.lan", "from": "pbx@lan.ru", "to": ["adm@lan.ru"],
                       "username": "pbx"}}  # fmt: skip
    r = admin.post("/api/notification-channels", json=body)
    assert r.status_code == 201, r.text
    ch = r.json()
    assert (
        ch["has_secret"] is True and "p@ss-mail" not in admin.get("/api/notification-channels").text
    )
    with Session(admin.engine) as db:
        enc = db.scalar(sa.select(NotificationChannel.secret_encrypted))
        assert enc and "p@ss-mail" not in enc
    # None — пароль не менять, "" — убрать
    assert admin.put(f"/api/notification-channels/{ch['id']}", json={**body, "secret": None}
                     ).json()["has_secret"] is True  # fmt: skip
    assert admin.put(f"/api/notification-channels/{ch['id']}", json={**body, "secret": ""}
                     ).json()["has_secret"] is False  # fmt: skip
    assert admin.post("/api/notification-channels", json=body).status_code == 409
    bad = admin.post("/api/notification-channels",
                     json={"name": "H", "kind": "webhook", "config": {"url": "ftp://x"}})  # fmt: skip
    assert bad.status_code == 422
    assert admin.delete(f"/api/notification-channels/{ch['id']}").status_code == 204
    assert admin.delete(f"/api/notification-channels/{ch['id']}").status_code == 404
    with Session(admin.engine) as db:
        acts = set(db.scalars(sa.select(AuditLog.action).where(AuditLog.action.like("channel_%"))))
    assert acts == {"channel_created", "channel_updated", "channel_deleted"}


def test_channel_test_button(admin, monkeypatch):
    r = admin.post("/api/notification-channels",
                   json={"name": "W", "kind": "webhook", "config": {"url": "http://127.0.0.1:9/h"}})  # fmt: skip
    cid = r.json()["id"]
    res = admin.post(f"/api/notification-channels/{cid}/test").json()
    assert res["ok"] is False and res["error"]  # порт закрыт
    got = []
    monkeypatch.setitem(notify_service.SENDERS, "webhook", lambda ch, ev, st: got.append(ev))
    assert admin.post(f"/api/notification-channels/{cid}/test").json() == {
        "ok": True,
        "error": None,
    }
    assert got and got[0]["code"] == "test"
    assert admin.get("/api/notification-channels").json()["items"][0]["last_error"] is None


def test_send_email_uses_smtp(monkeypatch, client):
    log = []

    class Fake:
        def __init__(self, host, port, **kw):
            log.append(("conn", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, **kw):
            log.append("tls")

        def login(self, u, p):
            log.append(("login", u, p))

        def send_message(self, m):
            log.append(("msg", m["Subject"], m["To"]))

    monkeypatch.setattr(notify_service.smtplib, "SMTP", Fake)
    ch = NotificationChannel(
        name="m", kind="email", secret_encrypted=encrypt("pw"),
        config={"host": "mail.lan", "port": 587, "security": "starttls", "from": "p@l",
                "to": ["a@l", "b@l"], "username": "u"},
    )  # fmt: skip
    ev = {"id": 1, "at": "t", "level": "error", "source": "ha", "code": "c", "title": "Сбой",
          "details": {"a": 1}, "node": "n1", "count": 2}  # fmt: skip
    notify_service.send_email(ch, ev, "Цех")
    assert log[0] == ("conn", "mail.lan", 587) and "tls" in log and ("login", "u", "pw") in log
    assert log[-1][0] == "msg" and "Цех" in log[-1][1] and log[-1][2] == "a@l, b@l"


def test_permissions(client):
    make_user(client.engine, "op")
    login(client, "op")
    assert client.get("/api/events").status_code == 403
    assert client.get("/api/notification-channels").status_code == 403
    client.cookies.clear()
    assert client.get("/api/events").status_code == 401


def test_settings_validation(admin):
    assert (
        admin.put("/api/settings", json={"values": {"events.retention_days": 0}}).status_code == 422
    )
    assert admin.put("/api/settings", json={"values": {"monitoring.trunk_check_seconds": 90000}}
                     ).status_code == 422  # fmt: skip
    assert admin.put("/api/settings", json={"values": {"monitoring.trunk_check_seconds": 120}}
                     ).status_code == 200  # fmt: skip


def test_antifraud_incoming_creates_event(admin):
    from nodus import antifraud_service as af

    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    admin.post("/api/extensions", json={"number": "1001", "name": "Иванов"})
    admin.post("/api/number-lists", json={"list_kind": "black", "pattern": "+79123456701"})
    with Session(admin.engine) as db:
        af.on_incoming(db, "89123456701", "1001")
        af.on_incoming(db, "89123456701", "1001")
        db.commit()
    ev = [e for e in events(admin.engine) if e.code == "fraud_call"]
    assert len(ev) == 1 and ev[0].count == 2 and ev[0].details["signals"] == ["blacklist"]
