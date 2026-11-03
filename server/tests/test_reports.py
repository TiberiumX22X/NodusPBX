import io
import zipfile

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus.models import AuditLog
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    return client


def call(
    c, uid, caller, callee, *, answered_by="", billsec=0, status="ANSWER", direction="internal"
):
    with Session(c.engine) as db:
        cdr = cdrs.start_call(db, uniqueid=uid, direction=direction, caller=caller, callee=callee,
                              trunk_id=None, suspicious=False, rejected_reason=None)  # fmt: skip
        cdrs.finish_call(db, cdr.id, duration=billsec + 3, billsec=billsec, dialstatus=status,
                         answered_by=answered_by or callee)  # fmt: skip
        db.commit()


def seed(c):
    for n, name in (("1001", "Иванов"), ("1002", "Петров"), ("1003", "Сидоров")):
        assert c.post("/api/extensions", json={"number": n, "name": name}).status_code == 201
    call(c, "u1", "1001", "1002", billsec=60)
    call(c, "u2", "1001", "1003", billsec=30)
    call(c, "u3", "1002", "1001", status="NOANSWER", answered_by="")
    call(c, "u4", "1003", "1002", status="BUSY", answered_by="")


def test_fields_and_run(admin):
    seed(admin)
    f = admin.get("/api/reports/fields").json()
    assert "caller" in [x["id"] for x in f["fields"]] and f["default"]
    r = admin.post("/api/reports/run", json={"fields": ["caller", "callee", "disposition"]}).json()
    assert r["total"] == 4 and [c["id"] for c in r["columns"]] == [
        "caller",
        "callee",
        "disposition",
    ]
    assert len(r["rows"][0]) == 3
    r = admin.post("/api/reports/run", json={"fields": ["caller"], "extension": "1003"}).json()
    assert r["total"] == 2
    r = admin.post("/api/reports/run", json={"disposition": "busy"}).json()
    assert r["total"] == 1
    r = admin.post("/api/reports/run", json={"date_from": "2000-01-01", "date_to": "2000-01-02"})
    assert r.json()["total"] == 0


def test_validation(admin):
    assert admin.post("/api/reports/run", json={"fields": ["нет"]}).status_code == 422
    assert admin.post("/api/reports/run", json={"direction": "x"}).status_code == 422
    r = admin.post("/api/reports/run", json={"date_from": "2026-02-01", "date_to": "2026-01-01"})
    assert r.status_code == 422


def test_group_filter(admin):
    seed(admin)
    g = admin.post("/api/groups", json={"name": "Отдел"}).json()
    ext = admin.get("/api/extensions").json()
    e = next(x for x in ext if x["number"] == "1003")
    admin.put(f"/api/extensions/{e['id']}",
              json={"number": "1003", "name": "Сидоров", "group_ids": [g["id"]]})  # fmt: skip
    r = admin.post("/api/reports/run", json={"group_id": g["id"]}).json()
    assert r["total"] == 2
    empty = admin.post("/api/groups", json={"name": "Пусто"}).json()
    assert admin.post("/api/reports/run", json={"group_id": empty["id"]}).json()["total"] == 0


def test_kpi(admin):
    seed(admin)
    k = admin.post("/api/reports/kpi", json={}).json()
    s = k["summary"]
    assert (s["total"], s["answered"], s["missed"], s["busy"]) == (4, 2, 1, 1)
    assert s["answer_rate"] == 50 and s["talk_seconds"] == 90 and s["avg_talk_seconds"] == 45
    assert k["by_direction"]["internal"] == 4 and len(k["by_hour"]) == 24 and sum(k["by_hour"]) == 4
    assert sum(d["total"] for d in k["by_day"]) == 4
    assert {t["number"] for t in k["top_answerers"]} == {"1002", "1003"}
    empty = admin.post("/api/reports/kpi", json={"extension": "9999"}).json()
    assert empty["summary"]["total"] == 0 and empty["summary"]["answer_rate"] == 0


def test_export_xlsx_csv_and_audit(admin):
    seed(admin)
    r = admin.post("/api/reports/export", json={"fields": ["caller", "callee"], "title": "Т"})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "xl/worksheets/sheet1.xml" in z.namelist()
    sheet = z.read("xl/worksheets/sheet1.xml").decode()
    assert "1001" in sheet and "Откуда" in sheet
    r = admin.post("/api/reports/export", json={"fields": ["caller"], "format": "csv"})
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0] == "Откуда" and len(text.splitlines()) == 5
    assert admin.post("/api/reports/export", json={"format": "pdf"}).status_code == 422
    with Session(admin.engine) as db:
        n = db.scalar(sa.select(sa.func.count()).select_from(AuditLog)
                      .where(AuditLog.action == "report_exported"))  # fmt: skip
    assert n == 2


def test_saved_reports(admin):
    spec = {"fields": ["caller"], "date_from": "2026-01-01", "direction": "internal"}
    r = admin.post("/api/reports/saved", json={"name": "Мой", "spec": spec})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["spec"]["date_from"] == "2026-01-01"
    assert admin.post("/api/reports/saved", json={"name": "Мой", "spec": spec}).status_code == 409
    assert admin.post("/api/reports/saved", json={"name": " ", "spec": spec}).status_code == 422
    assert (
        admin.post("/api/reports/saved", json={"name": "Х", "spec": {"fields": ["z"]}}).status_code
        == 422
    )
    r = admin.put(f"/api/reports/saved/{rid}", json={"name": "Новый", "spec": {}})
    assert r.status_code == 200 and r.json()["name"] == "Новый"
    assert [x["name"] for x in admin.get("/api/reports/saved").json()] == ["Новый"]
    assert admin.delete(f"/api/reports/saved/{rid}").status_code == 200
    assert admin.delete(f"/api/reports/saved/{rid}").status_code == 404
    assert admin.put(f"/api/reports/saved/{rid}", json={"name": "а", "spec": {}}).status_code == 404


def test_needs_login(client):
    assert client.get("/api/reports/fields").status_code == 401
    assert client.post("/api/reports/export", json={}).status_code == 401
