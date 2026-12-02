import io
import os
import wave

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import media_service as ms
from nodus.models import AuditLog
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock, tmp_path, monkeypatch):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    from sqlalchemy import select

    from nodus.models import Setting
    with Session(client.engine) as db:
        row = db.scalar(select(Setting).where(Setting.key == "ivr.sounds_dir"))
        row.value = str(tmp_path / "sounds")
        db.commit()
    reloads = []
    monkeypatch.setattr(ms, "reload_moh", lambda: reloads.append(1) or True)
    client.reloads = reloads
    client.sounds = tmp_path / "sounds"
    return client


def wav_bytes(seconds=1.0):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))
    return buf.getvalue()


def upload(c, name):
    r = c.post("/api/sounds", params={"name": name}, content=wav_bytes())
    assert r.status_code == 201, r.text
    return r.json()["id"]


def mk_ext(c, number, name="Н"):
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def route(c, name, args):
    with Session(c.engine) as db:
        return agi.handle_route(db, name, args)


def test_moh_playlist_builds_links_in_order_and_reloads(admin):
    a, b, c3 = upload(admin, "А"), upload(admin, "Б"), upload(admin, "В")
    r = admin.put("/api/moh", json={"sound_ids": [c3, a]})
    assert r.status_code == 200 and r.json()["reloaded"] is True and r.json()["files"] == 2
    d = admin.sounds / "moh"
    assert sorted(os.listdir(d)) == ["01.wav", "02.wav"]
    assert os.path.realpath(d / "01.wav") == os.path.realpath(admin.sounds / f"{c3}.wav")
    assert os.path.realpath(d / "02.wav") == os.path.realpath(admin.sounds / f"{a}.wav")
    assert [t["name"] for t in admin.get("/api/moh").json()["tracks"]] == ["В", "А"]
    admin.put("/api/moh", json={"sound_ids": [b]})  # список заменяется целиком
    assert os.listdir(d) == ["01.wav"] and len(admin.reloads) == 2
    assert os.path.realpath(d / "01.wav") == os.path.realpath(admin.sounds / f"{b}.wav")
    admin.put("/api/moh", json={"sound_ids": []})
    assert os.listdir(d) == ["00-silence.wav"]  # пустой список: секунда тишины вместо музыки
    with Session(admin.engine) as db:
        acts = [x.action for x in db.scalars(select(AuditLog))]
    assert acts.count("moh_changed") == 3


def test_moh_reload_failure_is_reported_not_fatal(admin, monkeypatch):
    monkeypatch.setattr(ms, "reload_moh", lambda: False)
    a = upload(admin, "А")
    r = admin.put("/api/moh", json={"sound_ids": [a]})
    assert r.status_code == 200 and r.json()["reloaded"] is False
    assert admin.get("/api/moh").json()["sound_ids"] == [a]  # список сохранён


def test_moh_validation(admin):
    a = upload(admin, "А")
    assert admin.put("/api/moh", json={"sound_ids": [a, a]}).status_code == 422
    assert admin.put("/api/moh", json={"sound_ids": [999]}).status_code == 422
    assert admin.get("/api/moh").json()["sound_ids"] == []


def test_sound_in_use_cannot_be_deleted(admin):
    a, b = upload(admin, "А"), upload(admin, "Б")
    admin.put("/api/moh", json={"sound_ids": [a]})
    admin.put("/api/system-messages", json={"busy": b})
    d = admin.delete(f"/api/sounds/{a}")
    assert d.status_code == 409 and "музыка на удержании" in d.json()["detail"]
    d = admin.delete(f"/api/sounds/{b}")
    assert d.status_code == 409 and "занято" in d.json()["detail"]
    used = {s["id"]: s["used_by"] for s in admin.get("/api/sounds").json()}
    assert used[a] == 1 and used[b] == 1
    admin.put("/api/moh", json={"sound_ids": []})
    admin.put("/api/system-messages", json={})
    assert admin.delete(f"/api/sounds/{a}").status_code == 200


def test_messages_roundtrip_and_validation(admin):
    a, b = upload(admin, "А"), upload(admin, "Б")
    assert admin.get("/api/system-messages").json() == {"invalid_number": 0, "busy": 0, "error": 0}
    out = admin.put("/api/system-messages", json={"invalid_number": a, "error": b}).json()
    assert out == {"invalid_number": a, "busy": 0, "error": b}
    assert admin.get("/api/system-messages").json() == out
    assert admin.put("/api/system-messages", json={"busy": 999}).status_code == 422
    with Session(admin.engine) as db:
        assert "system_messages_changed" in [x.action for x in db.scalars(select(AuditLog))]


def test_plan_gets_message_paths(admin):
    a, b, c3 = upload(admin, "Нет"), upload(admin, "Занято"), upload(admin, "Ошибка")
    mk_ext(admin, "1001")
    mk_ext(admin, "1002")
    admin.put("/api/system-messages", json={"invalid_number": a, "busy": b, "error": c3})
    base = str(admin.sounds)
    v = route(admin, "internal", ["1001", "1999", "m1"])  # номер в плане, но не назначен
    assert v["NODUS_ACTION"] == "reject" and v["NODUS_MSG"] == f"{base}/{a}"
    assert v["NODUS_CAUSE"] == "1"
    v = route(admin, "internal", ["1001", "89121234567", "m2"])  # нет прав на внешний набор
    assert v["NODUS_ACTION"] == "reject" and v["NODUS_MSG"] == f"{base}/{c3}"
    v = route(admin, "internal", ["1001", "1002", "m3"])
    assert (
        v["NODUS_ACTION"] == "dial"
        and v["NODUS_MSG_BUSY"] == f"{base}/{b}"
        and v["NODUS_MSG"] == ""
    )


def test_no_messages_by_default(admin):
    mk_ext(admin, "1001")
    mk_ext(admin, "1002")
    v = route(admin, "internal", ["1001", "1999", "n1"])
    assert v["NODUS_MSG"] == "" and v["NODUS_MSG_BUSY"] == ""
    v = route(admin, "internal", ["1001", "1002", "n2"])
    assert v["NODUS_MSG_BUSY"] == ""


def test_message_with_missing_file_is_skipped(admin):
    a = upload(admin, "А")
    mk_ext(admin, "1001")
    admin.put("/api/system-messages", json={"invalid_number": a})
    os.remove(admin.sounds / f"{a}.wav")
    v = route(admin, "internal", ["1001", "1999", "o1"])
    assert v["NODUS_ACTION"] == "reject" and v["NODUS_MSG"] == ""


def test_incoming_gets_busy_but_never_reject_message(admin):
    a, b = upload(admin, "Нет"), upload(admin, "Занято")
    e1 = mk_ext(admin, "1001")
    t = admin.post("/api/trunks", json={"name": "Т", "host": "10.0.0.1"}).json()
    admin.post("/api/inbound-routes", json={"pattern": "70001", "trunk_id": t["id"],
               "dest_type": "extension", "extension_id": e1["id"]})  # fmt: skip
    admin.put("/api/system-messages", json={"invalid_number": a, "error": a, "busy": b})
    v = route(admin, "incoming", [str(t["id"]), "89270000000", "70001", "p1"])
    assert v["NODUS_ACTION"] == "dial" and v["NODUS_MSG_BUSY"] == f"{admin.sounds}/{b}"
    v = route(admin, "incoming", [str(t["id"]), "89270000000", "79999", "p2"])
    assert v["NODUS_ACTION"] == "reject" and v["NODUS_MSG"] == ""  # внешнему звонящему не сообщаем


def test_antifraud_reject_has_no_message(admin):
    a = upload(admin, "А")
    e1 = mk_ext(admin, "1001")
    t = admin.post("/api/trunks", json={"name": "Т", "host": "10.0.0.1"}).json()
    admin.post("/api/inbound-routes", json={"pattern": "70001", "trunk_id": t["id"],
               "dest_type": "extension", "extension_id": e1["id"]})  # fmt: skip
    admin.put("/api/system-messages", json={"invalid_number": a, "error": a})
    admin.put("/api/settings", json={"values": {"antifraud.mode": "enforce"}})
    admin.post("/api/number-lists", json={"list_kind": "black", "pattern": "89270000000"})
    v = route(admin, "incoming", [str(t["id"]), "89270000000", "70001", "q1"])
    assert v["NODUS_ACTION"] == "reject" and v["NODUS_MSG"] == ""


def test_plan_vars_exposes_message_keys():
    v = agi.plan_vars({"action": "reject", "reason": "x", "msg": "/s/1"})
    assert v["NODUS_MSG"] == "/s/1" and v["NODUS_MSG_BUSY"] == ""


def test_permissions(client, fake_clock):
    assert client.get("/api/moh").status_code == 401
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    assert client.put("/api/moh", json={"sound_ids": []}).status_code in (401, 403)
    assert client.put("/api/system-messages", json={}).status_code in (401, 403)
