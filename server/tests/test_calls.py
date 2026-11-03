import os
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import cdr_service as cdrs
from nodus import clock
from nodus.models import Cdr, Recording
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock, tmp_path):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    r = client.put("/api/settings/recordings.dir", json={"value": str(tmp_path / "rec")})
    assert r.status_code == 200, r.text
    return client


def mk_ext(c, number, name):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    assert c.post("/api/extensions", json={"number": number, "name": name}).status_code == 201


def route(c, name, args):
    with Session(c.engine) as db:
        return agi.handle_route(db, name, args)


def make_call(c, caller="1001", callee="1002", uid="100.1"):
    v = route(c, "internal", [caller, callee, uid])
    return v


def test_call_lifecycle_and_recording(admin):
    mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    v = make_call(admin)
    cdr_id = int(v["NODUS_CDR"])
    assert v["NODUS_REC"].endswith(f"/{cdr_id}.wav") and v["NODUS_ACTION"] == "dial"
    os.makedirs(os.path.dirname(v["NODUS_REC"]), exist_ok=True)
    with open(v["NODUS_REC"], "wb") as f:
        f.write(b"RIFF....WAVEdata" + b"\0" * 400)
    route(admin, "hangup", ["", "12", str(cdr_id), "15", "ANSWER", "PJSIP/1002-0000000a"])
    with Session(admin.engine) as db:
        c = db.get(Cdr, cdr_id)
        assert (c.disposition, c.billsec, c.answered_by, c.direction) == (
            "answered",
            12,
            "1002",
            "internal",
        )
        assert cdrs.register_recording(db, cdr_id, v["NODUS_REC"]).size_bytes > 400
    rows = admin.get("/api/calls").json()
    assert rows["total"] == 1 and rows["items"][0]["recording_id"]
    rid = rows["items"][0]["recording_id"]
    assert rows["items"][0]["caller_country"] == ""  # внутренний звонок: страны нет
    # отдельный список записей: поиск по номеру, длительности, добавочному
    lst = admin.get("/api/recordings").json()
    assert lst["total"] == 1 and lst["items"][0]["recording_id"] == rid
    assert admin.get("/api/recordings?q=1002").json()["total"] == 1
    assert admin.get("/api/recordings?q=9999").json()["total"] == 0
    assert admin.get("/api/recordings?min_seconds=60").json()["total"] == 0
    assert admin.get("/api/recordings?extension=1002&min_seconds=10").json()["total"] == 1
    r = admin.get(f"/api/recordings/{rid}/audio")
    assert r.status_code == 200 and r.headers["content-type"].startswith("audio/")
    assert len(r.content) > 400
    admin.get(f"/api/recordings/{rid}/audio?download=1")
    part = admin.get(f"/api/recordings/{rid}/audio", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and len(part.content) == 100
    log = admin.get("/api/recording-access").json()
    assert [x["action"] for x in log] == ["download", "listen"] and log[0]["user"] == "boss"


def test_missed_busy_rejected_and_inbound(admin):
    mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    v = make_call(admin, uid="1.1")
    route(admin, "hangup", ["", "0", v["NODUS_CDR"], "20", "NOANSWER", ""])
    v = make_call(admin, uid="1.2")
    route(admin, "hangup", ["", "0", v["NODUS_CDR"], "3", "BUSY", ""])
    v = make_call(admin, "1001", "1555", uid="1.3")  # номер не назначен
    assert v["NODUS_ACTION"] == "reject"
    t = admin.post("/api/trunks", json={"name": "Т", "host": "10.0.0.1"}).json()
    v = route(admin, "incoming", [str(t["id"]), "89270000000", "70000", "1.4"])
    assert v["NODUS_ACTION"] == "reject"
    items = {i["disposition"]: i for i in admin.get("/api/calls").json()["items"]}
    assert set(items) == {"no_answer", "busy", "rejected"}
    assert admin.get("/api/calls?disposition=busy").json()["total"] == 1
    assert admin.get("/api/calls?direction=inbound").json()["total"] == 1
    assert admin.get("/api/calls?q=1555").json()["total"] == 1
    assert admin.get("/api/calls?extension=1001&has_recording=false").json()["total"] == 3
    assert admin.get("/api/calls?has_recording=true").json()["total"] == 0
    assert admin.get("/api/calls?direction=bad").status_code == 422
    csv = admin.get("/api/calls.csv")
    assert csv.status_code == 200 and "Откуда" in csv.text and "89270000000" in csv.text
    assert "нет ответа" in csv.text and "занято" in csv.text  # колонка «Ответил» не пустая


def test_date_filter_uses_station_timezone(admin):
    mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    make_call(admin)
    # даты считаются по часовому поясу станции, а не по UTC (после 19:00 UTC дата уже другая)
    tz = ZoneInfo(
        next(
            s["value"] for s in admin.get("/api/settings").json() if s["key"] == "station.timezone"
        )
    )
    today = clock.utcnow().astimezone(tz).date().isoformat()
    assert admin.get(f"/api/calls?date_from={today}&date_to={today}").json()["total"] == 1
    old = (clock.utcnow() - timedelta(days=5)).astimezone(tz).date().isoformat()
    assert admin.get(f"/api/calls?date_to={old}").json()["total"] == 0


def test_recording_path_must_stay_in_recordings_dir_and_expiry(admin, tmp_path):
    mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    v = make_call(admin)
    cid = int(v["NODUS_CDR"])
    route(admin, "hangup", ["", "5", str(cid), "9", "ANSWER", "PJSIP/1002-0000000b"])
    outside = tmp_path / "secret.wav"
    outside.write_bytes(b"x" * 10)
    with Session(admin.engine) as db:
        rec = Recording(cdr_id=cid, node="n", path=str(outside), format="wav", size_bytes=10,
                        expires_at=clock.utcnow() - timedelta(days=1))  # fmt: skip
        db.add(rec)
        db.commit()
        rid = rec.id
    assert admin.get(f"/api/recordings/{rid}/audio").status_code == 404
    inside = tmp_path / "rec" / "x.wav"
    inside.parent.mkdir(parents=True, exist_ok=True)
    inside.write_bytes(b"y" * 10)
    with Session(admin.engine) as db:
        db.get(Recording, rid).path = str(inside)
        db.commit()
        out = cdrs.purge(db)
    assert out["files"] == 1 and not inside.exists()
    assert admin.get(f"/api/recordings/{rid}/audio").status_code == 410
    # журнал звонков чистится по своему сроку
    admin.put("/api/settings/cdr.retention_days", json={"value": 1})
    with admin.engine.begin() as c:
        c.execute(sa.text("UPDATE cdr SET started_at = now() - interval '3 days'"))
    with Session(admin.engine) as db:
        assert cdrs.purge(db)["calls"] == 1
    assert admin.get("/api/calls").json()["total"] == 0


def test_settings_validation_and_auth(admin, client):
    assert admin.put("/api/settings/recordings.dir", json={"value": "rel/path"}).status_code == 422
    assert admin.put("/api/settings/recordings.dir", json={"value": "/a/../etc"}).status_code == 422
    assert admin.put("/api/settings/recordings.format", json={"value": "mp3"}).status_code == 422
    client.cookies.clear()
    assert client.get("/api/calls").status_code == 401
    assert client.get("/api/recordings/1/audio").status_code == 401
    assert client.get("/api/recordings").status_code == 401


def test_delete_recording_removes_file_and_is_audited(admin):
    from nodus.models import AuditLog

    mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    v = make_call(admin)
    cdr_id = int(v["NODUS_CDR"])
    os.makedirs(os.path.dirname(v["NODUS_REC"]), exist_ok=True)
    with open(v["NODUS_REC"], "wb") as f:
        f.write(b"RIFF....WAVEdata" + b"\0" * 400)
    route(admin, "hangup", ["", "12", str(cdr_id), "15", "ANSWER", "PJSIP/1002-0000000a"])
    with Session(admin.engine) as db:
        rid = cdrs.register_recording(db, cdr_id, v["NODUS_REC"]).id
    assert admin.delete(f"/api/recordings/{rid}").status_code == 200
    assert not os.path.exists(v["NODUS_REC"])
    assert admin.delete(f"/api/recordings/{rid}").status_code == 404
    assert admin.get(f"/api/recordings/{rid}/audio").status_code == 410
    with Session(admin.engine) as db:
        n = db.scalar(
            sa.select(sa.func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "recording_deleted")
        )
    assert n == 1
