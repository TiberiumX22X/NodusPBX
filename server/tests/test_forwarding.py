from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import forward_service as fwd
from tests.helpers import login, login_admin, make_user
from tests.test_callplan import internal, mk_ext, targets


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def today(c):
    with Session(c.engine) as db:
        return fwd.today(db)


def put(c, ext, dest, **kw):
    body = {"extension_ids": [ext["id"]], "condition": "always", "dest_type": "extension",
            "dest_id": dest["id"], **kw}  # fmt: skip
    r = c.post("/api/forwards", json=body)
    assert r.status_code == 201, r.text
    return r


def test_always_replaces_own_phone(admin):
    a, b, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б"), mk_ext(admin, "1003", "В")
    put(admin, a, c)
    plan = internal(admin, "1002", "1001")
    assert targets(plan) == [["PJSIP/1003"]]
    assert internal(admin, "1001", "1002")["steps"][0]["targets"] == ["PJSIP/1002"]
    _ = b


def test_conditional_forward_goes_after_own_phone(admin):
    a, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1003", "В")
    mk_ext(admin, "1002", "Б")
    put(admin, a, c, condition="busy")
    plan = internal(admin, "1002", "1001")
    assert targets(plan) == [["PJSIP/1001"], ["PJSIP/1003"]]
    assert plan["steps"][1]["when"] == "BUSY"
    v = agi.plan_vars(plan)
    assert v["NODUS_W2"] == "BUSY" and "NODUS_W1" not in v
    put(admin, a, c, condition="unavailable")
    plan = internal(admin, "1002", "1001")
    assert [s.get("when") for s in plan["steps"]] == [None, "BUSY", "CHANUNAVAIL|CONGESTION"]


def test_ring_group_target_marks_continuation_steps(admin):
    a = mk_ext(admin, "1001", "А")
    m1, m2 = mk_ext(admin, "1002", "Б"), mk_ext(admin, "1003", "В")
    g = admin.post("/api/ring-groups", json={"number": "1200", "name": "Г", "strategy": "linear",
                   "timeout_seconds": 15, "member_ids": [m1["id"], m2["id"]]})  # fmt: skip
    assert g.status_code == 201, g.text
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "condition": "no_answer",
                   "dest_type": "ring_group", "dest_id": g.json()["id"]})  # fmt: skip
    assert r.status_code == 201, r.text
    steps = internal(admin, "1002", "1001")["steps"]
    assert [s.get("when") for s in steps] == [None, "NOANSWER", "+"]


def test_period_and_enabled(admin):
    a, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1003", "В")
    mk_ext(admin, "1002", "Б")
    d = today(admin)
    put(admin, a, c, starts_on=(d + timedelta(days=2)).isoformat())
    rows = admin.get("/api/forwards").json()
    assert rows[0]["status"] == "scheduled" and rows[0]["status_label"] == "По расписанию"
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1001"]]
    fid = rows[0]["id"]
    body = {"condition": "always", "dest_type": "extension", "dest_id": c["id"],
            "starts_on": (d - timedelta(days=3)).isoformat(),
            "ends_on": (d - timedelta(days=1)).isoformat()}  # fmt: skip
    assert admin.put(f"/api/forwards/{fid}", json=body).json()["status"] == "ended"
    body = {**body, "starts_on": d.isoformat(), "ends_on": d.isoformat()}
    assert admin.put(f"/api/forwards/{fid}", json=body).json()["status"] == "active"
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1003"]]
    body["enabled"] = False
    assert admin.put(f"/api/forwards/{fid}", json=body).json()["status"] == "off"
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1001"]]


def test_loops_are_rejected_and_chain_is_followed(admin):
    a, b, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б"), mk_ext(admin, "1003", "В")
    mk_ext(admin, "1004", "Г")
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "dest_type": "extension",
                   "dest_id": a["id"]})  # fmt: skip
    assert r.status_code == 422
    put(admin, a, b)
    r = admin.post("/api/forwards", json={"extension_ids": [b["id"]], "dest_type": "extension",
                   "dest_id": a["id"]})  # fmt: skip
    assert r.status_code == 409
    put(admin, b, c)  # цепочка А → Б → В
    assert targets(internal(admin, "1004", "1001")) == [["PJSIP/1003"]]


def test_external_validation_and_unroutable_falls_back(admin):
    a = mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    bad = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "dest_type": "external",
                     "dest_number": "abc"})  # fmt: skip
    assert bad.status_code == 422
    ok = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "dest_type": "external",
                    "dest_number": "8 900-111-22-33"})  # fmt: skip
    assert ok.status_code == 201
    row = admin.get("/api/forwards").json()[0]
    assert row["external"] is True and row["target"]["number"] == "89001112233"
    # маршрута на внешний номер нет — звонок остаётся на своём телефоне
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1001"]]


def test_bulk_filters_audit_and_permission(admin):
    a, b, c = (
        mk_ext(admin, "1001", "Иванов"),
        mk_ext(admin, "1002", "Петров"),
        mk_ext(admin, "1003", "Сидоров"),
    )
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"], b["id"]],
                   "dest_type": "extension", "dest_id": c["id"], "note": "отпуск"})  # fmt: skip
    assert r.json() == {"count": 2, "created": 2}
    again = admin.post(
        "/api/forwards",
        json={"extension_ids": [a["id"]], "dest_type": "extension", "dest_id": c["id"]},
    ).json()
    assert again["created"] == 0  # правило того же условия заменяется
    assert len(admin.get("/api/forwards").json()) == 2
    assert [x["number"] for x in admin.get("/api/forwards?q=петров").json()] == ["1002"]
    assert [x["number"] for x in admin.get("/api/forwards?q=сидоров").json()] == ["1001", "1002"]
    assert admin.get("/api/forwards?status=ended").json() == []
    assert admin.get("/api/forwards?condition=busy").json() == []
    fid = admin.get("/api/forwards?q=1002").json()[0]["id"]
    assert admin.delete(f"/api/forwards/{fid}").status_code == 200
    assert admin.delete(f"/api/forwards/{fid}").status_code == 404
    from sqlalchemy import func, select

    from nodus.models import AuditLog

    with Session(admin.engine) as db:
        n = db.scalar(select(func.count()).select_from(AuditLog)
                      .where(AuditLog.action.in_(("forward_set", "forward_removed"))))  # fmt: skip
    assert n == 4


def test_operator_cannot_manage_forwarding(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    assert login(client, "op").status_code == 200
    assert client.get("/api/forwards").status_code == 403


@pytest.mark.parametrize("cond", ["sometimes", ""])
def test_bad_condition(admin, cond):
    a, b = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б")
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "condition": cond,
                   "dest_type": "extension", "dest_id": b["id"]})  # fmt: skip
    assert r.status_code == 422
