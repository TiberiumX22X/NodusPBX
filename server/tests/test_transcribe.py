# ruff: noqa: F811
import io
import zipfile

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import transcribe_service as ts
from nodus.models import Cdr, Recording, Transcript
from tests.helpers import login, make_user
from tests.test_media import admin  # noqa: F401


@pytest.fixture()
def stt(admin, tmp_path):
    rec_dir = tmp_path / "rec"
    rec_dir.mkdir()
    admin.put("/api/settings/recordings.dir", json={"value": str(rec_dir)})
    admin.put("/api/settings/transcribe.dir", json={"value": str(tmp_path / "stt")})
    admin.put("/api/settings/transcribe.enabled", json={"value": True})
    admin.rec_dir = rec_dir
    admin.stt_dir = tmp_path / "stt"
    return admin


def model_zip(top="vosk-model-small-ru"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{top}/am/final.mdl", "x")
        z.writestr(f"{top}/conf/model.conf", "x")
    return buf.getvalue()


def add_rec(c, name="a.wav", billsec=30, write=True):
    p = c.rec_dir / name
    if write:
        p.write_bytes(b"RIFF")
    with Session(c.engine) as db:
        cdr = Cdr(direction="inbound", caller="89001112233", callee="1001", billsec=billsec)
        db.add(cdr)
        db.flush()
        rec = Recording(cdr_id=cdr.id, node="n", path=str(p), format="wav")
        db.add(rec)
        db.commit()
        return rec.id


def upload_model(c, blob=None):
    return c.post(
        "/api/transcripts/model",
        content=blob or model_zip(),
        headers={"Content-Type": "application/octet-stream"},
    )


def test_model_upload_and_status(stt):
    st = stt.get("/api/transcripts/status").json()
    assert st["model"] is False and st["enabled"] is True
    r = upload_model(stt)
    assert r.status_code == 200 and r.json()["model"] is True
    assert (stt.stt_dir / "model" / "am" / "final.mdl").is_file()
    assert upload_model(stt, b"not a zip").status_code == 422
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../evil.txt", "x")
    assert upload_model(stt, bad.getvalue()).status_code == 422
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as z:
        z.writestr("readme.txt", "x")
    assert upload_model(stt, empty.getvalue()).status_code == 422


def test_run_once_and_search(stt):
    upload_model(stt)
    r1 = add_rec(stt, "a.wav")
    add_rec(stt, "b.wav", billsec=3)  # короткий разговор не берём
    texts = {"a.wav": "здравствуйте нужен счёт на оплату"}
    with Session(stt.engine) as db:
        assert ts.run_once(db, lambda p, m: texts[p.rsplit("/", 1)[1]]) == 1
        assert ts.run_once(db, lambda p, m: "лишнее") == 0
    res = stt.get("/api/transcripts", params={"q": "СЧЁТ"}).json()
    assert res["total"] == 1 and res["items"][0]["recording_id"] == r1
    assert "оплату" in res["items"][0]["text"]
    assert stt.get("/api/transcripts", params={"q": "самолёт"}).json()["total"] == 0
    assert stt.get("/api/transcripts", params={"q": "100%"}).json()["total"] == 0
    assert stt.get("/api/transcripts/status").json()["done"] == 1


def test_failure_then_retry(stt):
    upload_model(stt)
    rid = add_rec(stt, "gone.wav", write=False)
    with Session(stt.engine) as db:
        assert ts.run_once(db) == 1
        t = db.scalar(select(Transcript))
        assert t.status == "failed" and "не найден" in t.error
    assert stt.post(f"/api/transcripts/{rid}/retry").status_code == 200
    assert stt.post("/api/transcripts/99999/retry").status_code == 404
    with Session(stt.engine) as db:
        assert db.scalar(select(Transcript)).status == "queued"


def test_off_or_no_model_does_nothing(stt):
    add_rec(stt)
    with Session(stt.engine) as db:
        assert ts.run_once(db, lambda p, m: "x") == 0  # модели нет
    upload_model(stt)
    stt.put("/api/settings/transcribe.enabled", json={"value": False})
    with Session(stt.engine) as db:
        assert ts.run_once(db, lambda p, m: "x") == 0


def test_permissions_and_settings(stt):
    assert stt.put("/api/settings/transcribe.min_seconds", json={"value": -1}).status_code == 422
    bad = stt.put("/api/settings/transcribe.dir", json={"value": "относительный"})
    assert bad.status_code == 422
    make_user(stt.engine, "oper", role="operator")
    stt.post("/api/auth/logout")
    assert login(stt, "oper").status_code == 200
    assert upload_model(stt).status_code == 403
    assert stt.post("/api/transcripts/1/retry").status_code == 403


def test_manual_transcribe_works_when_auto_is_off(stt):
    rid = add_rec(stt)
    assert stt.post(f"/api/transcripts/{rid}/transcribe").status_code == 409  # модели нет
    upload_model(stt)
    stt.post("/api/transcripts/disable")
    assert stt.post(f"/api/transcripts/{rid}/transcribe").status_code == 202
    assert stt.get("/api/transcripts/status").json()["queued"] == 1
    with Session(stt.engine) as db:
        assert ts.run_once(db, lambda p, m: "ручной текст") == 1
        assert ts.run_once(db, lambda p, m: "x") == 0  # автоматический режим выключен
    st = stt.get("/api/transcripts/status").json()
    assert st["done"] == 1 and st["queued"] == 0 and st["last"]["ok"] is True
    assert stt.post(f"/api/transcripts/{rid}/transcribe").status_code == 202  # заново
    assert stt.post("/api/transcripts/99999/transcribe").status_code == 404
    got = stt.get("/api/recordings").json()["items"][0]
    assert got["transcript"] == "queued"


def test_enable_disable_reload_and_worker_state(stt, monkeypatch):
    upload_model(stt)
    assert stt.post("/api/transcripts/enable").json()["enabled"] is True
    assert stt.post("/api/transcripts/disable").json()["enabled"] is False
    assert stt.get("/api/transcripts/status").json()["worker"] is False  # служба ещё не отмечалась
    monkeypatch.setattr(ts, "has_vosk", lambda: True)
    ts._seen_reload[0] = ""
    assert stt.post("/api/transcripts/reload").status_code == 202
    with Session(stt.engine) as db:
        ts.tick(db, loader=lambda d: object())
    st = stt.get("/api/transcripts/status").json()
    assert st["worker"] is True and st["model_loaded"] is True
    assert st["last"]["ok"] is True and "работает" in st["last"]["message"]
    # неисправная модель: причина видна в портале
    stt.post("/api/transcripts/reload")
    ts._model_cache.clear()

    def broken(_d):
        raise RuntimeError("битый файл модели")

    with Session(stt.engine) as db:
        ts.tick(db, loader=broken)
    st = stt.get("/api/transcripts/status").json()
    assert st["model_loaded"] is False and "битый файл" in st["last"]["message"]


def test_transcribe_controls_need_rights_and_service_keys_protected(stt):
    assert stt.put("/api/settings/transcribe.state", json={"value": {}}).status_code == 422
    make_user(stt.engine, "oper", role="operator")
    stt.post("/api/auth/logout")
    assert login(stt, "oper").status_code == 200
    for path in ("enable", "disable", "reload"):
        assert stt.post(f"/api/transcripts/{path}").status_code == 403
    assert stt.get("/api/transcripts/log").status_code == 403
