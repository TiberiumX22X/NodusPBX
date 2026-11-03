from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from nodus import antifraud_service as af
from tests.helpers import login, login_admin, make_user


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


def add(c, kind, pattern, **kw):
    return c.post("/api/number-lists", json={"list_kind": kind, "pattern": pattern, **kw})


def set_setting(c, key, value):
    assert c.put("/api/settings", json={"values": {key: value}}).status_code == 200


def test_normalize_and_patterns():
    assert af.normalize_number("8 (912) 345-67-01") == "+79123456701"
    assert af.normalize_number("79123456701") == "+79123456701"
    assert af.normalize_number("1001") == "1001"
    assert af.normalize_pattern("8495*") == "+7495*"
    assert af.normalize_pattern("8-927-555-01-xx") == "+79275550 1XX".replace(" ", "")
    for bad in ("84*95", "abc", "", "8**"):
        with pytest.raises(ValueError):
            af.normalize_pattern(bad)
    assert af.pattern_type("+7495*") == "prefix"
    assert af.pattern_type("+7927555 01XX".replace(" ", "")) == "mask"
    assert af.pattern_type("+79123456701") == "exact"
    assert af.pattern_matches("+7495*", "+74951234567")
    assert not af.pattern_matches("+7495*", "+74961234567")
    assert af.pattern_matches("+7927555 01XX".replace(" ", ""), "+79275550118")
    assert not af.pattern_matches("+79123456701", "+791234567010")


def test_lists_crud_scope_and_check(admin):
    r = add(admin, "black", "8-912-345-67-01", comment="ночные")
    assert r.status_code == 201 and r.json()["pattern"] == "+79123456701"
    assert r.json()["type"] == "exact" and r.json()["scope"] == "Вся станция"
    assert add(admin, "black", "89123456701").status_code == 409
    assert add(admin, "black", "8912a").status_code == 422
    assert add(admin, "grey", "123").status_code == 422
    assert add(admin, "black", "123", valid_until="2000-01-01T00:00:00Z").status_code == 422
    assert add(admin, "black", "123", scope_group_id=9999).status_code == 422
    add(admin, "white", "8912*")
    got = admin.get("/api/number-lists-check", params={"number": "8 912 345 67 01"}).json()
    assert got["verdict"] == "white" and got["black"]["pattern"] == "+79123456701"
    assert (
        admin.get("/api/number-lists-check", params={"number": "89270000000"}).json()["verdict"]
        is None
    )
    assert len(admin.get("/api/number-lists", params={"kind": "black"}).json()) == 1
    eid = admin.get("/api/number-lists", params={"kind": "white"}).json()[0]["id"]
    assert admin.delete(f"/api/number-lists/{eid}").status_code == 200
    assert admin.delete(f"/api/number-lists/{eid}").status_code == 404


def test_group_scope_and_expiry(admin, client, fake_clock):
    e1, e2 = mk_ext(admin, "1001", "Иванов"), mk_ext(admin, "1002", "Петров")
    g = admin.post("/api/groups", json={"name": "Бухгалтерия"}).json()
    admin.put(
        f"/api/extensions/{e1['id']}",
        json={"number": "1001", "name": "Иванов", "group_ids": [g["id"]]},
    )
    r = add(
        admin,
        "black",
        "8927*",
        scope_group_id=g["id"],
        valid_until=(fake_clock() + timedelta(days=2)).isoformat(),
    )
    assert r.status_code == 201 and r.json()["scope"] == "Группа «Бухгалтерия»"
    with Session(client.engine) as db:
        assert af.lookup_lists(db, "+79270001122", e1["id"])["verdict"] == "black"
        assert af.lookup_lists(db, "+79270001122", e2["id"])["verdict"] is None
        assert af.lookup_lists(db, "+79270001122")["verdict"] is None
    fake_clock.advance(3 * 86400)
    with Session(client.engine) as db:
        assert af.lookup_lists(db, "+79270001122", e1["id"])["verdict"] is None


def test_csv_import_dry_run_and_apply(admin):
    mk_ext(admin, "1001", "Иванов")
    admin.post("/api/groups", json={"name": "Склад"})
    text = (
        "номер;тип;область;действует до;комментарий\n"
        "8495*;Префикс;Вся станция;31.12.2099;реклама\n"
        "89123456701;Точный;;;ночной\n"
        ";Точный;;;\n"
        "8927*;Мусор;;;\n"
        "8904*;Префикс;Группа «Нет такой»;;\n"
        "8800*;Точный;;;\n"
        "8905*;Префикс;Склад;01.01.2000;\n"
    )
    dry = admin.post("/api/number-lists-import", json={"list_kind": "black", "csv": text}).json()
    assert dry["total"] == 7 and dry["ok"] == 2 and dry["applied"] == 0 and len(dry["errors"]) == 5
    assert [e["line"] for e in dry["errors"]] == [4, 5, 6, 7, 8]
    assert admin.get("/api/number-lists").json() == []
    done = admin.post(
        "/api/number-lists-import", json={"list_kind": "black", "csv": text, "apply": True}
    ).json()
    assert done["applied"] == 2
    rows = admin.get("/api/number-lists").json()
    assert {r["source"] for r in rows} == {"file"} and len(rows) == 2
    exp = admin.get("/api/number-lists-export.csv", params={"kind": "black"})
    assert "+7495*" in exp.text and "31.12.2099" in exp.text and "бессрочно" in exp.text


def test_incoming_flow_modes_and_whitelist(admin, client):
    e1 = mk_ext(admin, "1001", "Иванов")
    add(admin, "black", "+79123456701")
    with Session(client.engine) as db:
        res = af.on_incoming(db, "8 912 345 67 01", "1001")
        db.commit()
    assert res["signals"] == ["blacklist"] and res["action"] == "marked"  # наблюдение
    set_setting(admin, "antifraud.mode", "enforce")
    with Session(client.engine) as db:
        res = af.on_incoming(db, "89123456701", "1001")
        db.commit()
    assert res["action"] == "rejected"
    add(admin, "white", "+79123456701")
    with Session(client.engine) as db:
        res = af.on_incoming(db, "89123456701", "1001")
        db.commit()
    assert res["action"] == "pass" and res["event_id"] is None
    events = admin.get("/api/antifraud/events").json()
    assert [e["action"] for e in events] == ["rejected", "marked"]
    assert events[0]["callee_name"] == "Иванов" and events[0]["signals"][0]["title"].startswith(
        "Номер из чёрного"
    )
    assert e1


def test_range_scan_and_repeats_and_spoof(admin, client, fake_clock):
    for n in range(1001, 1011):
        mk_ext(admin, str(n), f"Сотрудник {n}")
    rule = admin.get("/api/antifraud/rules").json()
    assert [r["code"] for r in rule][:2] == ["range_scan", "spoof_own"]
    admin.put(
        "/api/antifraud/rules/range_scan",
        json={"enabled": True, "window_seconds": 600, "threshold": 3},
    )
    admin.put(
        "/api/antifraud/rules/repeats",
        json={"enabled": True, "window_seconds": 3600, "threshold": 4},
    )
    signals = []
    for n in (1001, 1002, 1003):
        with Session(client.engine) as db:
            signals.append(af.on_incoming(db, "89270001122", str(n))["signals"])
            db.commit()
    assert signals == [[], [], ["range_scan"]]
    with Session(client.engine) as db:  # четвёртый вызов — и повторы
        assert af.on_incoming(db, "89270001122", "1001")["signals"] == ["range_scan", "repeats"]
        db.commit()
    with Session(client.engine) as db:  # подмена внутреннего номера на внешней линии
        assert af.on_incoming(db, "1005", "1001")["signals"] == ["spoof_own"]
        assert af.on_incoming(db, "1005", "1001", external_line=False)["signals"] == []
        db.commit()
    admin.put("/api/antifraud/rules/spoof_own", json={"enabled": False})
    with Session(client.engine) as db:
        assert af.on_incoming(db, "1005", "1001")["signals"] == []
        db.commit()
    fake_clock.advance(7200)  # окна истекли: вызов снова не подозрителен
    with Session(client.engine) as db:
        assert af.on_incoming(db, "89270001122", "1001")["signals"] == []
        db.commit()


def test_pattern_rule_on_hangup(admin, client):
    mk_ext(admin, "1001", "Иванов")
    set_setting(admin, "station.timezone", "UTC")
    r = admin.put(
        "/api/antifraud/rules/pattern",
        json={
            "enabled": True,
            "params": {"patterns": ["8495*"], "hour_from": 0, "hour_to": 23, "max_duration": 6},
        },
    )
    assert r.status_code == 200 and r.json()["params"]["patterns"] == ["+7495*"]
    bad = admin.put(
        "/api/antifraud/rules/pattern", json={"enabled": True, "params": {"patterns": ["8*9"]}}
    )
    assert bad.status_code == 422
    with Session(client.engine) as db:
        a = af.on_incoming(db, "84951112233", "1001")
        out = af.on_hangup(db, a["attempt_id"], 4)
        long = af.on_incoming(db, "84951112233", "1001")
        out_long = af.on_hangup(db, long["attempt_id"], 60)
        other = af.on_incoming(db, "89001112233", "1001")
        out_other = af.on_hangup(db, other["attempt_id"], 3)
        db.commit()
    assert out["signals"] == ["pattern"] and out["action"] == "observed"
    assert out_long["signals"] == [] and out_other["signals"] == []


def test_rule_validation(admin):
    assert admin.put("/api/antifraud/rules/nope", json={"enabled": True}).status_code == 404
    assert admin.put("/api/antifraud/rules/repeats", json={"enabled": True}).status_code == 422
    assert (
        admin.put(
            "/api/antifraud/rules/repeats",
            json={"enabled": True, "window_seconds": 0, "threshold": 1},
        ).status_code
        == 422
    )
    r = admin.put(
        "/api/antifraud/rules/blacklist",
        json={"enabled": False, "window_seconds": 5, "threshold": 5},
    )
    assert r.status_code == 200 and r.json()["window_seconds"] is None  # у правила нет порогов


def test_complaints_to_proposal(admin):
    exts = [mk_ext(admin, str(1001 + i), f"С{i}") for i in range(3)]
    for e in exts[:2]:
        admin.post(
            "/api/antifraud/complaints", json={"caller": "8-927-555-01-18", "extension_id": e["id"]}
        )
    admin.post(
        "/api/antifraud/complaints", json={"caller": "89275550118", "extension_id": exts[0]["id"]}
    )
    assert admin.get("/api/antifraud/proposals").json() == []  # два разных сотрудника
    admin.post(
        "/api/antifraud/complaints", json={"caller": "89275550118", "extension_id": exts[2]["id"]}
    )
    props = admin.get("/api/antifraud/proposals").json()
    assert (
        len(props) == 1
        and props[0]["complaints"] == 3
        and props[0]["extensions"] == ["1001", "1002", "1003"]
    )
    assert admin.get("/api/antifraud/summary").json()["proposals"] == 1
    assert (
        admin.post("/api/antifraud/proposals/accept", json={"caller": "89275550118"}).status_code
        == 200
    )
    assert admin.get("/api/antifraud/proposals").json() == []
    assert admin.get("/api/number-lists").json()[0]["source"] == "complaint"
    assert (
        admin.post("/api/antifraud/proposals/accept", json={"caller": "89275550118"}).status_code
        == 404
    )
    assert (
        admin.post(
            "/api/antifraud/complaints", json={"caller": "5", "extension_id": 9999}
        ).status_code
        == 422
    )


def test_dismiss_proposal(admin):
    exts = [mk_ext(admin, str(1001 + i), f"С{i}") for i in range(3)]
    for e in exts:
        admin.post(
            "/api/antifraud/complaints", json={"caller": "89630001122", "extension_id": e["id"]}
        )
    assert len(admin.get("/api/antifraud/proposals").json()) == 1
    admin.post("/api/antifraud/proposals/dismiss", json={"caller": "89630001122"})
    assert admin.get("/api/antifraud/proposals").json() == []


def test_resolve_event_and_observation(admin, client):
    mk_ext(admin, "1001", "Иванов")
    add(admin, "black", "+79040001122")
    with Session(client.engine) as db:
        af.on_incoming(db, "89040001122", "1001")
        db.commit()
    ev = admin.get("/api/antifraud/events").json()[0]
    assert (
        admin.post(f"/api/antifraud/events/{ev['id']}/resolve", json={"to": "red"}).status_code
        == 422
    )
    assert (
        admin.post(f"/api/antifraud/events/{ev['id']}/resolve", json={"to": "white"}).status_code
        == 200
    )
    assert (
        admin.post(f"/api/antifraud/events/{ev['id']}/resolve", json={"to": "black"}).status_code
        == 409
    )
    assert admin.get("/api/antifraud/events").json()[0]["resolution"] == "whitelisted"
    s = admin.get("/api/antifraud/summary").json()
    assert s["mode"] == "observe" and s["observe_days"] == 14 and s["days_left"] == 14
    assert s["suspicious_24h"] == 1 and s["list_entries"] == 2
    assert admin.post("/api/antifraud/restart-observation").json()["days_left"] == 14


def test_number_report_and_audit(admin, client):
    e = mk_ext(admin, "1001", "Иванов")
    with Session(client.engine) as db:
        af.on_incoming(db, "89040001122", "1001")
        db.commit()
    admin.post("/api/antifraud/complaints", json={"caller": "89040001122", "extension_id": e["id"]})
    r = admin.get("/api/antifraud/number-report.csv", params={"number": "8 904 000 11 22"})
    assert r.status_code == 200 and "вызов" in r.text and "жалоба" in r.text
    actions = [a["action"] for a in admin.get("/api/audit", params={"limit": 50}).json()["items"]]
    assert "fraud_number_exported" in actions and "fraud_complaint_added" in actions


def test_permissions(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    assert client.get("/api/antifraud/rules").status_code == 403
    assert client.get("/api/number-lists").status_code == 403
    assert (
        client.post("/api/number-lists", json={"list_kind": "black", "pattern": "1"}).status_code
        == 403
    )


def test_event_links_to_recording_of_the_same_call(admin, client):
    from nodus.models import Cdr, Recording

    mk_ext(admin, "1001", "Иванов")
    add(admin, "black", "+79040001122")
    with Session(client.engine) as db:
        af.on_incoming(db, "89040001122", "1001")
        db.commit()
    ev = admin.get("/api/antifraud/events").json()[0]
    assert ev["recording_id"] is None  # записи ещё нет
    with Session(client.engine) as db:
        other = Cdr(direction="inbound", caller="+79990000000", callee="1001")
        mine = Cdr(direction="inbound", caller="89040001122", callee="1001")
        db.add_all([other, mine])
        db.flush()
        db.add(Recording(cdr_id=other.id, node="n", path="/x/o.wav", format="wav"))
        rec = Recording(cdr_id=mine.id, node="n", path="/x/m.wav", format="wav")
        db.add(rec)
        db.commit()
        rec_id = rec.id
    assert admin.get("/api/antifraud/events").json()[0]["recording_id"] == rec_id


def _outbound_calls(client, caller, numbers, disposition="answered"):
    from nodus import cdr_service as cdrs

    with Session(client.engine) as db:
        for n in numbers:
            c = cdrs.start_call(db, uniqueid=None, direction="outbound", caller=caller, callee=n)
            c.disposition = disposition
        db.commit()


def test_outbound_burst_blocks_after_limit(admin, client, fake_clock):
    r = admin.put("/api/antifraud/rules/out_burst", json={
        "enabled": True, "window_seconds": 3600, "threshold": 3,
        "params": {"scope": "intl_premium", "exempt": ["1099"]}})  # fmt: skip
    assert r.status_code == 200 and r.json()["params"]["exempt"] == ["1099"]
    intl = "810441234567890"
    _outbound_calls(admin, "1001", [intl, intl])
    _outbound_calls(
        admin, "1001", ["89001234567", "84951234567"]
    )  # мобильные и городские не в счёт
    with Session(client.engine) as db:
        assert af.on_outbound(db, "1001", intl)["action"] == "pass"  # третий вызов разрешён
        assert af.on_outbound(db, "1001", "89001234567")["action"] == "pass"  # не за рубеж
        db.commit()
    _outbound_calls(admin, "1001", [intl])
    with Session(client.engine) as db:  # лимит выбран: четвёртый; режим наблюдения только метит
        v = af.on_outbound(db, "1001", intl)
        assert v["action"] == "marked" and v["signals"] == ["out_burst"]
        db.commit()
    set_setting(admin, "antifraud.mode", "enforce")
    with Session(client.engine) as db:
        assert af.on_outbound(db, "1001", intl)["action"] == "rejected"
        assert (
            af.on_outbound(db, "1002", intl)["action"] == "pass"
        )  # у другого добавочного свой счёт
        db.commit()
    _outbound_calls(admin, "1099", [intl] * 5)
    with Session(client.engine) as db:  # исключение
        assert af.on_outbound(db, "1099", intl)["action"] == "pass"
        db.commit()
    fake_clock.advance(7200)  # окно прошло
    with Session(client.engine) as db:
        assert af.on_outbound(db, "1001", intl)["action"] == "pass"
        db.commit()


def test_outbound_burst_scope_and_rejected_not_counted(admin, client):
    admin.put("/api/antifraud/rules/out_burst", json={
        "enabled": True, "window_seconds": 3600, "threshold": 2,
        "params": {"scope": "paid"}})  # fmt: skip
    set_setting(admin, "antifraud.mode", "enforce")
    _outbound_calls(admin, "1001", ["89001234567", "88091234567"])  # мобильный и платный
    with Session(client.engine) as db:
        assert af.on_outbound(db, "1001", "89007654321")["action"] == "rejected"
        db.commit()
    _outbound_calls(admin, "1002", ["810441234567890"] * 3, disposition="rejected")
    with Session(client.engine) as db:  # отклонённые попытки счёт не забивают
        assert af.on_outbound(db, "1002", "810441234567890")["action"] == "pass"
        db.commit()


def test_outbound_burst_rule_validation(admin):
    base = {"enabled": True, "window_seconds": 60, "threshold": 1}
    for params in ({"scope": "все"}, {"exempt": ["abc"]}, {"exempt": "1001"}):
        assert admin.put("/api/antifraud/rules/out_burst",
                         json={**base, "params": params}).status_code == 422  # fmt: skip
    assert admin.put("/api/antifraud/rules/out_burst", json={"enabled": True}).status_code == 422
