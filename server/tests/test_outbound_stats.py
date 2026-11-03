from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from nodus import clock
from nodus import outbound_stats as os_
from nodus.models import Cdr
from nodus.stationtime import station_tz
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


@pytest.mark.parametrize("num,cat,country", [
    ("89271234567", "mobile", "Россия"),
    ("+79271234567", "mobile", "Россия"),
    ("88001234567", "toll_free", "Россия"),
    ("88091234567", "premium", "Россия"),
    ("84732123456", "national", "Россия"),
    ("81086123456789", "international", "Китай"),
    ("+498912345678", "international", "Германия"),
    ("87771234567", "international", "Казахстан"),
    ("112", "other", ""),
    ("", "other", ""),
])  # fmt: skip
def test_classify(num, cat, country):
    c, name = os_.classify(num)
    assert c == cat
    if cat == "international":
        assert name == country
    else:
        assert not country or name == country


def test_off_hours_rules():
    from datetime import datetime

    assert os_.is_off_hours(datetime(2026, 10, 10, 12))  # суббота
    assert os_.is_off_hours(datetime(2026, 10, 9, 23))  # пятница, ночь
    assert os_.is_off_hours(datetime(2026, 10, 9, 6))
    assert not os_.is_off_hours(datetime(2026, 10, 9, 12))


def test_stats_endpoint(admin):
    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    admin.post("/api/extensions", json={"number": "1001", "name": "Иванов"})
    now = clock.utcnow()
    with Session(admin.engine) as db:
        tz = station_tz(db)
        weekday = now.astimezone(tz) - timedelta(days=3)
        while weekday.weekday() >= 5:
            weekday -= timedelta(days=1)
        noon = weekday.replace(hour=12, minute=0, second=0, microsecond=0)
        night = weekday.replace(hour=23, minute=30, second=0, microsecond=0)
        rows = [
            ("1001", "89271234567", "answered", noon, 60),
            ("1001", "81086123456789", "answered", noon, 120),
            ("1001", "81086123456789", "no_answer", night, 0),
            ("1002", "88001234567", "answered", noon, 30),
        ]
        for i, (a, b, d, at, bill) in enumerate(rows):
            db.add(Cdr(uniqueid=f"o{i}", caller=a, callee=b, direction="outbound", disposition=d,
                       started_at=at.astimezone(now.tzinfo), billsec=bill))  # fmt: skip
        db.add(Cdr(uniqueid="in", caller="89001", callee="1001", direction="inbound",
                   disposition="answered", started_at=noon.astimezone(now.tzinfo)))  # fmt: skip
        db.commit()
    r = admin.get("/api/reports/outbound").json()
    assert r["total"] == 4
    cats = {c["id"]: c for c in r["categories"]}
    assert cats["mobile"]["calls"] == 1 and cats["international"]["calls"] == 2
    assert cats["international"]["answered"] == 1 and cats["international"]["seconds"] == 120
    assert cats["toll_free"]["calls"] == 1
    assert r["countries"][0]["country"] == "Китай" and r["countries"][0]["calls"] == 2
    ex = {e["number"]: e for e in r["extensions"]}
    assert ex["1001"]["name"] == "Иванов" and ex["1001"]["calls"] == 3
    assert ex["1001"]["off_hours"] == 1 and ex["1002"]["name"] == ""
    assert r["off_hours"]["night"] == 1
    only = admin.get("/api/reports/outbound", params={"extension": "1002"}).json()
    assert only["total"] == 1
    bad = admin.get(
        "/api/reports/outbound", params={"date_from": "2026-10-09", "date_to": "2026-10-01"}
    )
    assert bad.status_code == 422


def test_forwarded_calls_counted(admin):
    from nodus.cdr_service import forward_info

    plan = {"direction": "internal", "action": "dial",
            "steps": [{"targets": ["PJSIP/89271234567@trunk-3"], "timeout": 60}]}  # fmt: skip
    assert forward_info(plan, "1001") == ("89271234567", "1001", True)
    mixed = {**plan, "steps": [{"targets": ["PJSIP/1001"], "timeout": 20},
                               {"targets": ["PJSIP/88001234567@trunk-3"], "timeout": 60}]}  # fmt: skip
    assert forward_info(mixed, "1001") == ("88001234567", "1001", False)
    assert forward_info({**plan, "direction": "outbound"}, "1001") is None
    assert forward_info({**plan, "direction": "inbound"}, "74951")[1] == ""
    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    admin.post("/api/extensions", json={"number": "1001", "name": "Иванов"})
    now = clock.utcnow() - timedelta(hours=1)
    with Session(admin.engine) as db:
        db.add(Cdr(uniqueid="f1", caller="1005", callee="1001", direction="internal",
                   disposition="answered", started_at=now, billsec=40, forwarded_to="89271234567",
                   forwarded_by="1001", forwarded_sure=True, answered_by="trunk-3"))  # fmt: skip
        db.add(Cdr(uniqueid="f2", caller="1005", callee="1001", direction="internal",
                   disposition="no_answer", started_at=now, forwarded_to="88001234567",
                   forwarded_by="1001", forwarded_sure=False))  # fmt: skip
        db.add(Cdr(uniqueid="f3", caller="1005", callee="1001", direction="internal",
                   disposition="answered", started_at=now, billsec=10, forwarded_to="88001234567",
                   forwarded_by="1001", forwarded_sure=False, answered_by="1001"))  # fmt: skip
        db.add(Cdr(uniqueid="f4", caller="89001", callee="74951", direction="inbound",
                   disposition="answered", started_at=now, billsec=5, forwarded_to="89271234567",
                   forwarded_sure=True, answered_by="trunk-3"))  # fmt: skip
        db.commit()
    r = admin.get("/api/reports/outbound").json()
    assert r["total"] == 2 and r["forwarded"] == 2  # f1 и f4; f2, f3 ушли не наружу
    ex = {e["number"]: e for e in r["extensions"]}
    assert ex["1001"]["forwarded"] == 1 and ex["1001"]["mobile"] == 1
    assert ex["входящие"]["forwarded"] == 1
    only = admin.get("/api/reports/outbound", params={"extension": "1001"}).json()
    assert only["total"] == 1
