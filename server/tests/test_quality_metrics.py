# ruff: noqa: F811
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import quality_service as qs
from nodus.models import Cdr, Event
from tests.helpers import login, make_user
from tests.test_media import admin, mk_ext  # noqa: F401

GOOD = "ssrc=1;themssrc=2;lp=0;rxjitter=0.004;rxcount=500;txjitter=0.002;txcount=500;rlp=0;rtt=0.01"
BAD = "ssrc=1;themssrc=2;lp=30;rxjitter=0.05;rxcount=470;txjitter=0.002;txcount=500;rlp=5;rtt=0.4"


def test_parse():
    q = qs.parse(GOOD)
    assert q == {"loss": 0.0, "rloss": 0.0, "jitter": 4.0, "rtt": 10.0, "packets": 500.0}
    q = qs.parse(BAD)
    assert q["loss"] == 6.0 and q["rloss"] == 1.0 and q["jitter"] == 50.0 and q["rtt"] == 400.0
    assert qs.parse("") is None and qs.parse("rxcount=10;lp=0") is None and qs.parse("x") is None


_n = [0]


def call(admin, qos, caller="1001", callee="1002"):
    _n[0] += 1
    with Session(admin.engine) as db:
        v = agi.handle_route(db, "internal", [caller, callee, f"uq{_n[0]}"])
        cid = v["NODUS_CDR"]
        agi.handle_route(
            db, "hangup", ["", "30", cid, "35", "ANSWER", "PJSIP/1002-0000000a", "", "", qos]
        )
    return int(cid)


def test_store_report_and_event(admin):
    mk_ext(admin, "1001", "Иван")
    mk_ext(admin, "1002", "Пётр")
    ids = [call(admin, BAD) for _ in range(3)]
    call(admin, GOOD, caller="1002", callee="1001")
    call(admin, "")  # без RTCP: не учитывается
    with Session(admin.engine) as db:
        c = db.get(Cdr, ids[0])
        assert (c.qos_loss, c.qos_jitter, c.qos_packets) == (6.0, 50.0, 470)
        assert qs.check(db) == 1
        db.commit()
        ev = db.query(Event).filter(Event.code == "call_quality").one()
        assert "1001" in ev.title and ev.resolved_at is None
    r = admin.get("/api/quality").json()
    assert r["total"] == {"calls": 4, "bad": 3}
    first = r["parties"][0]
    assert first["who"] == "1001" and first["name"] == "Иван" and first["bad_pct"] == 100.0
    assert first["kind"] == "phone" and first["max_loss"] == 6.0
    assert len(r["worst"]) == 3 and r["worst"][0]["caller"] == "1001"
    assert admin.get("/api/quality?date_from=2026-02-01&date_to=2026-01-01").status_code == 422
    # улучшилось: события закрываются
    with Session(admin.engine) as db:
        for c in db.query(Cdr).filter(Cdr.qos_loss > 1):
            c.qos_loss = 0
            c.qos_rloss = c.qos_jitter = c.qos_rtt = 0
        db.commit()
        qs.check(db)
        db.commit()
        assert db.query(Event).filter(Event.code == "call_quality").one().resolved_at is not None


def test_metrics_formats_and_access(admin):
    mk_ext(admin, "1001")
    r = admin.get("/api/metrics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    t = r.text
    assert "# TYPE nodus_up gauge" in t and "nodus_up 1" in t
    assert 'nodus_extensions{state="offline"} 1' in t
    assert "nodus_calls_active 0" in t and 'nodus_events_open{level="error"}' in t
    j = admin.get("/api/metrics.json").json()
    assert j["nodus_up"] == 1 and j["nodus_extensions_offline"] == 1
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert admin.get("/api/metrics").status_code == 401
    assert login(admin, "oper").status_code == 200
    assert admin.get("/api/metrics").status_code in (200, 403)
