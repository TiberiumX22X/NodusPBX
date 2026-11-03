import pytest
from sqlalchemy.orm import Session

from nodus import callplan as cp
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk_ext(c, number, name):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def internal(c, caller, dialled):
    with Session(c.engine) as db:
        return cp.plan_internal(db, caller, dialled)


def incoming(c, trunk_id, caller, callee):
    with Session(c.engine) as db:
        plan = cp.plan_incoming(db, trunk_id, caller, callee)
        db.commit()
        return plan


def targets(plan):
    return [s["targets"] for s in plan["steps"]]


def test_internal_extension_and_rejects(admin):
    mk_ext(admin, "1001", "А")
    e2 = mk_ext(admin, "1002", "Б")
    p = internal(admin, "1001", "1002")
    assert (
        p["action"] == "dial" and targets(p) == [["PJSIP/1002"]] and p["steps"][0]["timeout"] == 30
    )
    assert internal(admin, "1001", "1555")["reason"] == "Номер не назначен"
    assert internal(admin, "9999", "1002")["action"] == "reject"  # звонящего нет
    admin.put(
        f"/api/extensions/{e2['id']}", json={"number": "1002", "name": "Б", "status": "disabled"}
    )
    assert internal(admin, "1001", "1002")["action"] == "reject"


def test_ring_group_strategies_fallback_and_memory(admin, client):
    e = [mk_ext(admin, str(1001 + i), f"С{i}") for i in range(4)]
    ids = [x["id"] for x in e]
    g = admin.post("/api/ring-groups", json={"number": "1200", "name": "Г", "strategy": "ringall",
        "timeout_seconds": 15, "member_ids": ids[:3], "fallback_type": "extension",
        "fallback_id": ids[3]}).json()  # fmt: skip
    p = internal(admin, "1001", "1200")
    assert targets(p) == [["PJSIP/1001", "PJSIP/1002", "PJSIP/1003"], ["PJSIP/1004"]]
    assert p["steps"][0]["timeout"] == 15 and p["group_id"] == g["id"]
    upd = {"number": "1200", "name": "Г", "strategy": "linear", "timeout_seconds": 15,
           "member_ids": ids[:3], "fallback_type": "none"}  # fmt: skip
    admin.put(f"/api/ring-groups/{g['id']}", json=upd)
    assert targets(internal(admin, "1004", "1200")) == [
        ["PJSIP/1001"],
        ["PJSIP/1002"],
        ["PJSIP/1003"],
    ]
    admin.put(f"/api/ring-groups/{g['id']}", json={**upd, "strategy": "memory"})
    with Session(client.engine) as db:
        cp.mark_answered(db, g["id"], "1002")
        db.commit()
    assert targets(internal(admin, "1004", "1200")) == [
        ["PJSIP/1003"],
        ["PJSIP/1001"],
        ["PJSIP/1002"],
    ]


def test_conference_and_pin(admin):
    mk_ext(admin, "1001", "А")
    admin.post(
        "/api/conference-rooms",
        json={"number": "1300", "name": "К", "pin": "4321", "max_participants": 5},
    )
    p = internal(admin, "1001", "1300")
    assert p["action"] == "conference"
    room = p["room"]
    assert (room["number"], room["pin"], room["max"]) == ("1300", "4321", 5)
    assert room["modpin"] == "" and room["record"] is False and room["profile"] == "default_user"


def test_outbound_via_trunk_with_backup_and_rewrite(admin):
    mk_ext(admin, "1001", "А")
    t1 = admin.post("/api/trunks", json={"name": "Основной", "host": "10.0.0.1"}).json()
    t2 = admin.post("/api/trunks", json={"name": "Резерв", "host": "10.0.0.2"}).json()
    admin.post("/api/outbound-routes", json={"prefix": "8", "strip_digits": 1, "add_prefix": "7",
        "trunk_id": t1["id"], "backup_trunk_id": t2["id"]})  # fmt: skip
    # без профиля внешние запрещены
    assert internal(admin, "1001", "89121234567")["action"] == "reject"
    prof = admin.post("/api/profiles", json={"name": "Все"}).json()
    admin.post("/api/directions", json={"name": "Россия", "kind": "prefix", "prefixes": ["8"]})
    dirs = admin.get("/api/directions").json()
    ext = next(x for x in admin.get("/api/extensions").json() if x["number"] == "1001")
    admin.put(
        f"/api/extensions/{ext['id']}",
        json={"number": "1001", "name": "А", "profile_id": prof["id"]},
    )
    admin.put(
        f"/api/profiles/{prof['id']}/matrix",
        json={"cells": {str(d["id"]): True for d in dirs}},
    )
    p = internal(admin, "1001", "89121234567")
    assert p["action"] == "dial", p
    assert p["number"] == "79121234567"
    assert targets(p) == [
        [f"PJSIP/79121234567@trunk-{t1['id']}"],
        [f"PJSIP/79121234567@trunk-{t2['id']}"],
    ]


def test_incoming_routes_schedule_antifraud(admin, client):
    e1, e2 = mk_ext(admin, "1001", "Днём"), mk_ext(admin, "1002", "Ночью")
    t = admin.post("/api/trunks", json={"name": "Т", "host": "10.0.0.1"}).json()
    admin.put("/api/settings", json={"values": {"station.timezone": "UTC"}})
    sch = admin.post("/api/schedules", json={"name": "О", "hours": {str(d): [["00:00", "23:59"]] for d in range(1, 8)},
        "main_type": "extension", "main_id": e1["id"], "alt_type": "extension", "alt_id": e2["id"]}).json()  # fmt: skip
    admin.post(
        "/api/inbound-routes",
        json={
            "pattern": "83476XXXXX",
            "trunk_id": t["id"],
            "dest_type": "schedule",
            "dest_id": sch["id"],
        },
    )
    p = incoming(admin, t["id"], "89270000000", "8347611111")
    assert p["action"] == "dial" and targets(p) == [["PJSIP/1001"]] and p["mark"] is False
    assert incoming(admin, t["id"], "89270000000", "70000")["reason"] == "Нет входящего маршрута"
    assert (
        incoming(admin, None, "89270000000", "8347611111")["action"] == "reject"
    )  # правило требует свой транк
    # антифрод: чёрный список; наблюдение — метка, блокировка — отклонение
    admin.post("/api/number-lists", json={"list_kind": "black", "pattern": "89270000000"})
    p = incoming(admin, t["id"], "89270000000", "8347611111")
    assert p["action"] == "dial" and p["mark"] is True
    admin.put("/api/settings", json={"values": {"antifraud.mode": "enforce"}})
    p = incoming(admin, t["id"], "89270000000", "8347611111")
    assert p["action"] == "reject" and "Антифрод" in p["reason"] and p["attempt_id"]
    admin.post("/api/number-lists", json={"list_kind": "white", "pattern": "89270000000"})
    assert incoming(admin, t["id"], "89270000000", "8347611111")["action"] == "dial"
