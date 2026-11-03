import pytest
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import PsContact
from nodus.stationtime import station_tz
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def test_monitor_states_and_active_calls(admin):
    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    ids = {}
    for n in ("1001", "1002", "1003", "1004"):
        ids[n] = admin.post("/api/extensions", json={"number": n, "name": f"Н{n}"}).json()["id"]
    admin.put(f"/api/extensions/{ids['1004']}",
              json={"number": "1004", "name": "Н1004", "status": "disabled"})  # fmt: skip
    exp = int(clock.utcnow().timestamp()) + 300
    with Session(admin.engine) as db:
        for i, (n, ua) in enumerate(
            [("1001", "Yealink T31"), ("1001", "Softphone"), ("1002", "Grandstream")]
        ):
            db.add(PsContact(id=f"{n}^{i}", endpoint=n, uri=f"sip:{n}@10.0.0.{i}", expiration_time=exp,
                             user_agent=ua, via_addr=f"10.0.0.{i}"))  # fmt: skip
        db.add(
            PsContact(id="1003^x", endpoint="1003", uri="sip:1003@x", expiration_time=exp - 1000)
        )
        db.commit()
    m = admin.get("/api/monitor").json()
    st = {e["number"]: e for e in m["extensions"]}
    assert st["1001"]["state"] == "online" and st["1001"]["registrations"] == 2
    uas = sorted(c["user_agent"] for c in st["1001"]["contacts"])
    assert uas == ["Softphone", "Yealink T31"] and all(
        c["expires_in"] > 0 for c in st["1001"]["contacts"]
    )
    assert st["1001"]["contacts"][0]["address"].startswith("10.0.0.")
    assert st["1002"]["state"] == "online" and st["1003"]["state"] == "offline"  # срок вышел
    assert st["1004"]["state"] == "disabled"
    assert (
        m["summary"]["online"] == 2
        and m["summary"]["offline"] == 1
        and m["summary"]["calls_now"] == 0
    )
    from nodus import agi_server as agi

    with Session(admin.engine) as db:
        agi.handle_route(db, "internal", ["1001", "1002", "9.1"])
    m = admin.get("/api/monitor").json()
    st = {e["number"]: e for e in m["extensions"]}
    assert m["summary"]["calls_now"] == 1 and m["summary"]["busy"] == 2
    assert st["1002"]["state"] == "busy" and m["calls"][0]["caller"] == "1001"
    admin.cookies.clear()
    assert admin.get("/api/monitor").status_code == 401


def test_today_and_week_stats_on_dashboard(admin):
    from datetime import timedelta

    from nodus.models import Cdr
    from nodus.routers import monitor

    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    for n in ("1001", "1002"):
        admin.post("/api/extensions", json={"number": n, "name": f"Н{n}"})
    now = clock.utcnow()
    with Session(admin.engine) as db:
        day0 = monitor.local_day_start(db, now)
        week0 = day0 - timedelta(days=day0.astimezone(station_tz(db)).weekday())
        mid = (now - day0) / 2  # середина сегодняшнего дня: всегда «сегодня» и не в будущем
        rows = [
            ("1001", "1002", "answered", now - mid),
            ("1001", "1002", "no_answer", now - mid),
            ("1002", "1001", "no_answer", day0 - timedelta(hours=1)),  # вчера
            ("1001", "89001112233", "answered", week0 + timedelta(minutes=1)),
            ("1001", "1002", "answered", week0 - timedelta(hours=1)),  # прошлая неделя
        ]
        for i, (a, b, d, at) in enumerate(rows):
            db.add(Cdr(uniqueid=f"w{i}", caller=a, callee=b, direction="internal",
                       disposition=d, started_at=at))  # fmt: skip
        db.commit()
    monitor._week_cache["at"] = None
    s = admin.get("/api/monitor").json()["summary"]
    extra = 1 if week0 == day0 else 0  # в понедельник «начало недели» — это тоже сегодня
    assert s["calls_today"] == 2 + extra and s["missed_today"] == 1
    assert abs(s["missed_share_today"] - 100 / (2 + extra)) < 1
    inweek = 4 if week0 + timedelta(minutes=1) < now else 3
    assert s["calls_week"] >= 2 and s["calls_week"] <= inweek
    assert s["top_week"][0]["number"] == "1001" and s["top_week"][0]["name"] == "Н1001"


def test_hours_peak_and_fraud_today(admin):
    from datetime import timedelta

    from nodus.models import Cdr, FraudEvent
    from nodus.routers import monitor

    now = clock.utcnow()
    with Session(admin.engine) as db:
        day0 = monitor.local_day_start(db, now)
        t0 = day0 + (now - day0) / 4  # внутри сегодняшнего дня
        for i, (a, b, off, dur, d) in enumerate([
            ("1001", "1002", 0, 600, "answered"),
            ("1003", "1004", 60, 600, "answered"),
            ("1005", "1006", 120, 60, "answered"),
            ("1007", "1008", 130, 5, "rejected"),  # отклонённый в пик не входит
        ]):  # fmt: skip
            st = t0 + timedelta(seconds=off)
            db.add(Cdr(uniqueid=f"p{i}", caller=a, callee=b, direction="internal", disposition=d,
                       started_at=st, ended_at=st + timedelta(seconds=dur)))  # fmt: skip
        for i, callee in enumerate(
            ["810441234567890", "88001234567", "89091234567", "88091234567"]
        ):
            st = t0 + timedelta(seconds=200 + i)
            db.add(Cdr(uniqueid=f"o{i}", caller="1001", callee=callee, direction="outbound",
                       disposition="no_answer", started_at=st, ended_at=st))  # fmt: skip
        db.add(Cdr(uniqueid="old", caller="1", callee="2", direction="internal",
                   disposition="answered", started_at=day0 - timedelta(hours=2),
                   ended_at=day0 - timedelta(hours=2) + timedelta(seconds=30)))  # fmt: skip
        db.add(FraudEvent(caller="79001", callee="1001", action="rejected", signals=[],
                          occurred_at=now))  # fmt: skip
        db.add(FraudEvent(caller="79002", callee="1001", action="observed", signals=[],
                          occurred_at=now))  # fmt: skip
        db.commit()
        tz = station_tz(db)
    monitor._today_cache["at"] = None
    s = admin.get("/api/monitor").json()["summary"]
    assert sum(s["hours_today"]) == 8 and len(s["hours_today"]) == 24
    assert s["abroad_today"] == 1 and s["premium_today"] == 1 and s["mobile_today"] == 1
    assert s["hours_today"][t0.astimezone(tz).hour] >= 1
    assert s["peak_today"] == 3 and s["peak_today_at"]
    assert s["fraud_today"] == 2 and s["fraud_blocked_today"] == 1
