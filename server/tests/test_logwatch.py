import socket
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from nodus import logwatch as lw
from nodus import syslog_service as sl
from nodus.models import AuditLog, Event, User
from tests.test_health import events


@pytest.fixture(autouse=True)
def _reset():
    lw._logs_tick[0] = lw.LOGS_EVERY - 1
    yield


def audit(db, action, at, ip="10.0.0.5", user_id=None):
    db.add(AuditLog(action=action, at=at, ip_address=ip, user_id=user_id))
    db.flush()


def make_user(db, login, role="administrator"):
    rid = db.scalar(text("SELECT id FROM roles WHERE name=:n"), {"n": role})
    u = User(login=login, password_hash="x", role_id=rid)
    db.add(u)
    db.flush()
    return u.id


def setting(engine, key, value):
    with engine.begin() as c:
        c.execute(
            text("UPDATE settings SET value=CAST(:v AS jsonb) WHERE key=:k"), {"k": key, "v": value}
        )


def run(engine, fn):
    with Session(engine) as db:
        fn(db)
        db.commit()


def test_network_of():
    assert lw.network_of("10.1.2.77") == "10.1.2.0/24"
    assert lw.network_of("2001:db8:1:2:3:4:5:6") == "2001:db8:1:2::/64"
    assert lw.network_of("::ffff:10.1.2.3") == "10.1.2.0/24"
    assert lw.network_of("мусор") is None
    assert lw.network_of(None) is None


def test_login_burst_and_recovery(migrated_engine, fake_clock):
    with Session(migrated_engine) as db:
        for _i in range(14):
            audit(db, "login_failed", fake_clock.now, ip="203.0.113.9")
        db.commit()
    run(migrated_engine, lw.check_logins)
    assert not events(migrated_engine, "login_burst")  # 14 < 15
    with Session(migrated_engine) as db:
        audit(db, "totp_failed", fake_clock.now, ip="203.0.113.9")
        db.commit()
    run(migrated_engine, lw.check_logins)
    ev = events(migrated_engine, "login_burst")
    assert len(ev) == 1 and "203.0.113.9" in ev[0].title and ev[0].resolved_at is None
    fake_clock.advance(7 * 60)  # окно в 5 минут прошло, но «тихих» 10 ещё нет
    run(migrated_engine, lw.check_logins)
    assert events(migrated_engine, "login_burst")[0].resolved_at is None
    fake_clock.advance(4 * 60)
    run(migrated_engine, lw.check_logins)
    assert events(migrated_engine, "login_burst")[0].resolved_at is not None


def test_login_burst_can_be_switched_off(migrated_engine, fake_clock):
    setting(migrated_engine, "security.fail_burst", "0")
    with Session(migrated_engine) as db:
        for _ in range(50):
            audit(db, "login_failed", fake_clock.now)
        db.commit()
    run(migrated_engine, lw.check_logins)
    assert not events(migrated_engine, "login_burst")


def test_admin_from_new_network_only_after_history(migrated_engine, fake_clock):
    with Session(migrated_engine) as db:
        admin = make_user(db, "boss")
        oper = make_user(db, "op", role="operator")
        db.commit()
    run(migrated_engine, lw.check_logins)  # первый запуск: курсор на конец журнала
    with Session(migrated_engine) as db:
        audit(db, "login_ok", fake_clock.now - timedelta(days=3), "10.0.0.5", admin)
        db.commit()
    # курсор уже позади этого входа: он считается «новым» без истории → тишина
    run(migrated_engine, lw.check_logins)
    assert not events(migrated_engine, "admin_new_network")
    with Session(migrated_engine) as db:
        audit(db, "login_ok", fake_clock.now, "10.0.0.77", admin)  # та же сеть /24
        audit(db, "login_ok", fake_clock.now, "198.51.100.4", oper)  # не администратор
        db.commit()
    run(migrated_engine, lw.check_logins)
    assert not events(migrated_engine, "admin_new_network")
    with Session(migrated_engine) as db:
        audit(db, "login_ok", fake_clock.now, "198.51.100.4", admin)
        db.commit()
    run(migrated_engine, lw.check_logins)
    ev = events(migrated_engine, "admin_new_network")
    assert len(ev) == 1 and "boss" in ev[0].title and "198.51.100.0/24" in ev[0].title
    run(migrated_engine, lw.check_logins)  # тот же вход второй раз не считается
    assert events(migrated_engine, "admin_new_network")[0].count == 1
    fake_clock.advance(8 * 86400)
    run(migrated_engine, lw.check_logins)
    assert events(migrated_engine, "admin_new_network")[0].resolved_at is not None


def test_reboot_unexpected_vs_requested(migrated_engine, fake_clock, monkeypatch):
    boot = ["aaa"]
    monkeypatch.setattr(lw, "_boot_id", lambda: boot[0])
    run(migrated_engine, lw.check_boot)  # первый запуск: запоминаем
    assert not events(migrated_engine, "unexpected_reboot")
    run(migrated_engine, lw.expect_reboot)
    fake_clock.advance(120)
    boot[0] = "bbb"
    run(migrated_engine, lw.check_boot)
    assert not events(migrated_engine, "unexpected_reboot")  # просили из портала
    boot[0] = "ccc"
    run(migrated_engine, lw.check_boot)
    ev = events(migrated_engine, "unexpected_reboot")
    assert len(ev) == 1 and ev[0].resolved_at is None
    fake_clock.advance(25 * 3600)
    run(migrated_engine, lw.check_boot)
    assert events(migrated_engine, "unexpected_reboot")[0].resolved_at is not None


def test_reboot_requested_long_ago_does_not_excuse(migrated_engine, fake_clock, monkeypatch):
    boot = ["aaa"]
    monkeypatch.setattr(lw, "_boot_id", lambda: boot[0])
    run(migrated_engine, lw.check_boot)
    run(migrated_engine, lw.expect_reboot)
    fake_clock.advance(3600)
    boot[0] = "bbb"
    run(migrated_engine, lw.check_boot)
    assert len(events(migrated_engine, "unexpected_reboot")) == 1


def test_logs_size_event_and_threshold_off(migrated_engine, tmp_path, monkeypatch):
    big = tmp_path / "a"
    big.mkdir()
    (big / "full").write_bytes(b"x" * 3 * 1024 * 1024)
    monkeypatch.setattr(lw, "LOG_DIRS", (str(big),))
    setting(migrated_engine, "logs.warn_mb", "2")
    run(migrated_engine, lw.check_logs)
    assert len(events(migrated_engine, "logs_big")) == 1
    (big / "full").write_bytes(b"x")
    lw._logs_tick[0] = lw.LOGS_EVERY
    run(migrated_engine, lw.check_logs)
    assert events(migrated_engine, "logs_big")[0].resolved_at is not None
    setting(migrated_engine, "logs.warn_mb", "0")
    (big / "full").write_bytes(b"x" * 3 * 1024 * 1024)
    lw._logs_tick[0] = lw.LOGS_EVERY
    run(migrated_engine, lw.check_logs)
    assert events(migrated_engine, "logs_big")[0].resolved_at is not None


def test_logs_measured_only_every_ten_minutes(migrated_engine, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(lw, "logs_size_mb", lambda: calls.append(1) or 0)
    lw._logs_tick[0] = 0
    for _ in range(5):
        run(migrated_engine, lw.check_logs)
    assert not calls


# ---- syslog -------------------------------------------------------------------------------


@pytest.fixture()
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(
        sl, "deliver", lambda host, port, proto, lines: box.append((host, port, proto, list(lines)))
    )
    return box


def configure(engine, **kv):
    for k, v in kv.items():
        setting(engine, "syslog." + k, v)


def test_forward_off_and_first_enable_skip_old(migrated_engine, sent, fake_clock):
    with Session(migrated_engine) as db:
        audit(db, "old_action", fake_clock.now)
        db.commit()
    run(migrated_engine, sl.forward)
    assert not sent
    configure(migrated_engine, enabled="true", host='"10.0.0.20"')
    run(migrated_engine, sl.forward)  # первый проход: только ставит курсор
    assert not sent
    with Session(migrated_engine) as db:
        audit(db, "user_created", fake_clock.now, user_id=make_user(db, "boss"))
        db.commit()
    run(migrated_engine, sl.forward)
    assert len(sent) == 1
    host, port, proto, lines = sent[0]
    assert (host, port, proto) == ("10.0.0.20", 514, "udp")
    assert len(lines) == 1 and lines[0].startswith("<38>1 ")  # auth(4)*8+info(6)
    assert " nodus - user_created - user=boss ip=10.0.0.5" in lines[0]
    run(migrated_engine, sl.forward)
    assert len(sent) == 1  # повторно не уходит


def test_forward_events_failed_logins_severity_and_secrets(migrated_engine, sent, fake_clock):
    configure(migrated_engine, enabled="true", host='"syslog.local"', protocol='"tcp"')
    run(migrated_engine, sl.forward)
    with Session(migrated_engine) as db:
        audit(db, "login_failed", fake_clock.now)
        db.add(
            AuditLog(action="x", at=fake_clock.now, details={"note": "password=hunter2 token: abc"})
        )
        db.add(
            Event(
                at=fake_clock.now,
                last_at=fake_clock.now,
                level="error",
                source="t",
                code="trunk_down",
                title="Линия\nупала",
            )
        )
        db.commit()
    run(migrated_engine, sl.forward)
    lines = sent[0][3]
    assert sent[0][2] == "tcp"
    assert any(ln.startswith("<36>1 ") and " login_failed " in ln for ln in lines)  # auth+warning
    assert any(ln.startswith("<131>1 ") and "error: Линия упала" in ln for ln in lines)
    joined = "\n".join(lines)
    assert "hunter2" not in joined and "abc" not in joined and "\n" not in lines[0]


def test_failed_delivery_keeps_cursor(migrated_engine, monkeypatch, fake_clock):
    configure(migrated_engine, enabled="true", host='"10.0.0.20"')
    run(migrated_engine, sl.forward)
    with Session(migrated_engine) as db:
        audit(db, "a1", fake_clock.now)
        db.commit()

    def broken(*a):
        raise sl.SyslogError("нет связи")

    monkeypatch.setattr(sl, "deliver", broken)
    with Session(migrated_engine) as db, pytest.raises(sl.SyslogError):
        sl.forward(db)
    box = []
    monkeypatch.setattr(sl, "deliver", lambda h, p, pr, lines: box.extend(lines))
    run(migrated_engine, sl.forward)
    assert len(box) == 1 and " a1 " in box[0]


def test_deliver_udp_and_tcp_really_send():
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))
    srv.settimeout(2)
    sl.deliver("127.0.0.1", srv.getsockname()[1], "udp", ["<14>1 a", "<14>1 b"])
    assert srv.recvfrom(100)[0] == b"<14>1 a" and srv.recvfrom(100)[0] == b"<14>1 b"
    srv.close()
    tcp = socket.socket()
    tcp.bind(("127.0.0.1", 0))
    tcp.listen(1)
    tcp.settimeout(2)
    sl.deliver("127.0.0.1", tcp.getsockname()[1], "tcp", ["l1", "l2"])
    conn, _ = tcp.accept()
    assert conn.recv(100) == b"l1\nl2\n"
    conn.close()
    port = tcp.getsockname()[1]
    tcp.close()
    with pytest.raises(sl.SyslogError, match="не принял"):
        sl.deliver("127.0.0.1", port, "tcp", ["x"])


@pytest.fixture()
def admin(client, fake_clock):
    from tests.helpers import login_admin
    from tests.helpers import make_user as mk_user

    _, secret = mk_user(client.engine, "boss2", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss2", secret)
    return client


def test_syslog_settings_validation(admin):
    put = lambda k, v: admin.put("/api/settings", json={"values": {k: v}})  # noqa: E731
    assert put("syslog.host", "10.0.0.20; rm -rf").status_code == 422
    assert put("syslog.host", "siem.local").status_code == 200
    assert put("syslog.port", 70000).status_code == 422
    assert put("syslog.protocol", "http").status_code == 422
    assert put("syslog.protocol", "tcp").status_code == 200
    assert put("syslog.state", {"audit_id": 0}).status_code == 422
    assert put("health.state", {}).status_code == 422
    assert put("security.fail_burst", -1).status_code == 422


def test_syslog_test_button(admin, monkeypatch):
    r = admin.post("/api/maintenance/syslog/test")
    assert r.status_code == 422 and "не задан" in r.json()["detail"]
    admin.put("/api/settings", json={"values": {"syslog.host": "siem.local"}})
    box = []
    monkeypatch.setattr(sl, "deliver", lambda *a: box.append(a))
    r = admin.post("/api/maintenance/syslog/test")
    assert r.status_code == 200 and "UDP" in r.json()["message"]
    assert box[0][0] == "siem.local" and "проверка" in box[0][3][0]
    assert admin.get("/api/maintenance/syslog").json()["enabled"] is False


def test_health_view_token_reads_overview_only(admin):
    t = admin.post("/api/api-tokens", json={"name": "Zabbix", "permissions": ["health.view"]})
    assert t.status_code == 201, t.text
    from fastapi.testclient import TestClient

    from nodus.main import app

    c = TestClient(app)
    h = {"Authorization": f"Bearer {t.json()['token']}"}
    r = c.get("/api/events/overview", headers=h)
    assert r.status_code == 200 and r.json()["score"] in (0, 1, 2, 3)
    assert c.get("/api/events", headers=h).status_code == 403
    assert c.get("/api/audit", headers=h).status_code in (403, 404)
