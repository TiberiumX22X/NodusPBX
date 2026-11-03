import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import recording_policy as rp
from nodus.models import AuditLog, RecordingTarget
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk_ext(c, number, name="Н"):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201
    return r.json()


def route(c, name, args):
    with Session(c.engine) as db:
        return agi.handle_route(db, name, args)


def put(c, internal="all", external="all", exts=(), trunks=()):
    r = c.put("/api/recording-policy", json={"internal_mode": internal, "external_mode": external,
                                             "extension_ids": list(exts), "trunk_ids": list(trunks)})  # fmt: skip
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def world(admin):
    e1, e2, e3 = mk_ext(admin, "1001"), mk_ext(admin, "1002"), mk_ext(admin, "1003")
    t1 = admin.post("/api/trunks", json={"name": "Т1", "host": "10.0.0.1"}).json()
    t2 = admin.post("/api/trunks", json={"name": "Т2", "host": "10.0.0.2"}).json()
    for t, did, e in ((t1, "70001", e1), (t2, "70002", e2)):
        admin.post("/api/inbound-routes", json={"pattern": did, "trunk_id": t["id"],
                                                "dest_type": "extension", "extension_id": e["id"]})  # fmt: skip
    return admin, (e1, e2, e3), (t1, t2)


def internal_rec(c, a, b, uid):
    return route(c, "internal", [a, b, uid])["NODUS_REC"]


def inbound_rec(c, trunk, did, uid):
    return route(c, "incoming", [str(trunk["id"]), "89270000000", did, uid])["NODUS_REC"]


def test_default_records_everything(world):
    c, (e1, e2, e3), (t1, t2) = world
    assert internal_rec(c, "1001", "1002", "a1") != ""
    assert inbound_rec(c, t1, "70001", "a2") != ""


def test_none_mode(world):
    c, *_ = world
    put(c, internal="none", external="none")
    assert internal_rec(c, "1001", "1002", "b1") == ""


def test_internal_selected_and_except(world):
    c, (e1, e2, e3), _ = world
    put(c, internal="selected", exts=[e1["id"]])
    assert internal_rec(c, "1001", "1002", "c1") != ""  # участвует 1001
    assert internal_rec(c, "1002", "1001", "c2") != ""  # и когда он вызываемый
    assert internal_rec(c, "1002", "1003", "c3") == ""
    put(c, internal="except", exts=[e1["id"]])
    assert internal_rec(c, "1001", "1002", "c4") == ""
    assert internal_rec(c, "1002", "1003", "c5") != ""


def test_external_by_trunk_and_extension(world):
    c, (e1, e2, e3), (t1, t2) = world
    put(c, external="selected", trunks=[t1["id"]])
    assert inbound_rec(c, t1, "70001", "d1") != ""  # линия в списке
    assert inbound_rec(c, t2, "70002", "d2") == ""
    put(c, external="selected", exts=[e2["id"]])  # по добавочному, к которому пришёл звонок
    assert inbound_rec(c, t1, "70001", "d3") == ""
    assert inbound_rec(c, t2, "70002", "d4") != ""
    put(c, external="except", trunks=[t1["id"]])
    assert inbound_rec(c, t1, "70001", "d5") == ""
    assert inbound_rec(c, t2, "70002", "d6") != ""


def test_modes_are_independent(world):
    c, (e1, e2, e3), (t1, t2) = world
    put(c, internal="none", external="all")
    assert internal_rec(c, "1001", "1002", "e1") == ""
    assert inbound_rec(c, t1, "70001", "e2") != ""


def test_master_switch_wins(world):
    c, *_ = world
    c.put("/api/settings", json={"values": {"recordings.enabled": False}})
    assert internal_rec(c, "1001", "1002", "f1") == ""


def test_conference_never_recorded_here(world):
    c, *_ = world
    c.post("/api/conference-rooms", json={"number": "1300", "name": "К", "pin": "4321",
                                          "max_participants": 5})  # fmt: skip
    v = route(c, "internal", ["1001", "1300", "g1"])
    assert v["NODUS_ACTION"] == "conference" and v["NODUS_REC"] == ""


def test_parties_ignores_trunk_targets():
    plan = {"steps": [{"targets": ["PJSIP/1001", "PJSIP/79121234567@trunk-3"]}]}
    assert rp.parties(plan, "1002", "89121234567") == {"1001", "1002", "89121234567"}
    # номер вне станции участником не становится: проверка идёт по таблице добавочных


def test_api_roundtrip_and_audit(world):
    c, (e1, e2, e3), (t1, t2) = world
    out = put(
        c, internal="selected", external="except", exts=[e1["id"], e3["id"]], trunks=[t2["id"]]
    )
    assert out["internal_mode"] == "selected" and out["external_mode"] == "except"
    assert {e["number"] for e in out["extensions"] if e["listed"]} == {"1001", "1003"}
    assert [t["name"] for t in out["trunks"] if t["listed"]] == ["Т2"]
    got = c.get("/api/recording-policy").json()
    assert got == out
    put(c, exts=[e1["id"]])  # список пересоздаётся
    with Session(c.engine) as db:
        assert len(list(db.scalars(select(RecordingTarget)))) == 1
        a = list(db.scalars(select(AuditLog).where(AuditLog.action == "recording_policy_changed")))
        assert len(a) == 2 and a[0].details["new"]["internal_mode"] == "selected"


def test_api_validation(world):
    c, (e1, *_), _ = world
    bad = c.put("/api/recording-policy", json={"internal_mode": "weird", "external_mode": "all"})
    assert bad.status_code == 422
    bad = c.put("/api/recording-policy", json={"internal_mode": "all", "external_mode": "all",
                                               "extension_ids": [999999]})  # fmt: skip
    assert bad.status_code == 422
    bad = c.put("/api/recording-policy", json={"internal_mode": "all", "external_mode": "all",
                                               "trunk_ids": [999999]})  # fmt: skip
    assert bad.status_code == 422


def test_deleted_extension_leaves_list(world):
    c, (e1, e2, e3), _ = world
    put(c, internal="selected", exts=[e1["id"]])
    assert c.delete(f"/api/extensions/{e1['id']}").status_code in (200, 204)
    assert internal_rec(c, "1002", "1003", "h1") == ""  # в списке больше нет живых добавочных


def test_permissions(client, fake_clock):
    assert client.get("/api/recording-policy").status_code == 401
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    r = client.put("/api/recording-policy", json={"internal_mode": "none", "external_mode": "none"})
    assert r.status_code in (401, 403)
