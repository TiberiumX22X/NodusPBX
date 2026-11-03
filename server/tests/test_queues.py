import io
import shutil
import wave

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import asterisk_sync
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock, tmp_path):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    client.put("/api/settings/ivr.sounds_dir", json={"value": str(tmp_path / "sounds")})
    return client


def mk_ext(c, number, name):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def wav_bytes(seconds=1.0, rate=8000, channels=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds) * channels)
    return buf.getvalue()


def route(c, name, args):
    with Session(c.engine) as db:
        return agi.handle_route(db, name, args)


def test_queue_crud_validation_and_numbers(admin):
    a, b = mk_ext(admin, "1001", "Иванов"), mk_ext(admin, "1002", "Петров")
    body = {"number": "1400", "name": "Поддержка", "strategy": "leastrecent", "max_wait": 120,
            "members": [{"extension_id": a["id"]}, {"extension_id": b["id"], "penalty": 2}],
            "fallback_type": "extension", "fallback_id": a["id"]}  # fmt: skip
    r = admin.post("/api/queues", json=body)
    assert r.status_code == 201, r.text
    q = r.json()
    assert [m["number"] for m in q["members"]] == ["1001", "1002"] and q["members"][1][
        "penalty"
    ] == 2
    assert q["fallback"].startswith("1001")
    assert admin.post("/api/queues", json={**body, "name": "Другая"}).status_code == 409  # номер
    assert (
        admin.post("/api/queues", json={**body, "number": "1401", "strategy": "x"}).status_code
        == 422
    )
    bad = {**body, "number": "1401", "name": "Х", "members": [{"extension_id": 9999}]}
    assert admin.post("/api/queues", json=bad).status_code == 422
    # номер очереди занят для добавочного
    assert admin.post(
        "/api/extensions", json={"number": "1400", "name": "Не получится"}
    ).status_code in (409, 422)
    assert (
        admin.put(f"/api/queues/{q['id']}", json={**body, "max_wait": 60}).json()["max_wait"] == 60
    )
    assert admin.delete(f"/api/extensions/{a['id']}").status_code in (200, 409)


def test_asterisk_tables_follow_queue(admin):
    a = mk_ext(admin, "1001", "Иванов")
    q = admin.post("/api/queues", json={"number": "1400", "name": "Поддержка",
                   "members": [{"extension_id": a["id"], "penalty": 1}],
                   "join_empty": False}).json()  # fmt: skip
    with admin.engine.connect() as c:
        row = c.execute(sa.text("select name, strategy, timeout, joinempty from queues")).one()
        assert row[0] == f"nodus-{q['id']}" and row[1] == "ringall" and row[2] == 20
        assert "unavailable" in row[3]
        m = c.execute(sa.text("select interface, penalty, paused from queue_members")).one()
        assert tuple(m) == ("PJSIP/1001", 1, 0)
    admin.delete(f"/api/queues/{q['id']}")
    with admin.engine.connect() as c:
        assert c.scalar(sa.text("select count(*) from queues")) == 0
        assert c.scalar(sa.text("select count(*) from queue_members")) == 0


def test_dialing_queue_and_fallback(admin):
    a = mk_ext(admin, "1001", "Иванов")
    mk_ext(admin, "1002", "Петров")
    q = admin.post("/api/queues", json={"number": "1400", "name": "Поддержка", "max_wait": 90,
                   "fallback_type": "extension", "fallback_id": a["id"]}).json()  # fmt: skip
    v = route(admin, "internal", ["1002", "1400", "u1"])
    assert v["NODUS_ACTION"] == "queue" and v["NODUS_QUEUE"] == f"nodus-{q['id']}"
    assert v["NODUS_QWAIT"] == "90" and v["NODUS_STEPS"] == "1" and v["NODUS_T1"] == "PJSIP/1001"
    assert v["NODUS_REC"].endswith(".wav")  # запись включается и в очереди


def test_sounds_upload_validation_and_delete_guard(admin):
    up = admin.post("/api/sounds", params={"name": "Привет"}, content=wav_bytes())
    assert up.status_code == 201, up.text
    sid = up.json()["id"]
    assert up.json()["duration_ms"] == 1000
    assert (
        admin.post("/api/sounds", params={"name": "Привет"}, content=wav_bytes()).status_code == 409
    )
    assert admin.post("/api/sounds", params={"name": "x"}, content=b"not a wav").status_code == 422
    # другой формат приводится к 8 кГц, если на станции есть ffmpeg, иначе отказ с пояснением
    want = 201 if shutil.which("ffmpeg") else 422
    for name, kw in (("y", {"rate": 16000}), ("z", {"channels": 2})):
        r = admin.post("/api/sounds", params={"name": name}, content=wav_bytes(**kw))
        assert r.status_code == want, r.text
        if want == 201:
            assert 900 <= r.json()["duration_ms"] <= 1100
    assert admin.get(f"/api/sounds/{sid}/audio").content == wav_bytes()
    ivr = admin.post("/api/ivr", json={"number": "1500", "name": "Меню", "sound_id": sid}).json()
    assert next(x for x in admin.get("/api/sounds").json() if x["id"] == sid)["used_by"] == 1
    assert admin.delete(f"/api/sounds/{sid}").status_code == 409
    admin.delete(f"/api/ivr/{ivr['id']}")
    assert admin.delete(f"/api/sounds/{sid}").status_code == 200
    assert admin.get(f"/api/sounds/{sid}/audio").status_code == 404


def test_ivr_flow(admin):
    a, b = mk_ext(admin, "1001", "Иванов"), mk_ext(admin, "1002", "Петров")
    sid = admin.post("/api/sounds", params={"name": "Привет"}, content=wav_bytes()).json()["id"]
    q = admin.post("/api/queues", json={"number": "1400", "name": "Поддержка"}).json()
    body = {"number": "1500", "name": "Меню", "sound_id": sid, "retries": 1,
            "options": [{"digit": "1", "dest_type": "extension", "dest_id": a["id"]},
                        {"digit": "2", "dest_type": "queue", "dest_id": q["id"]},
                        {"digit": "9", "dest_type": "none"}],
            "fail_type": "extension", "fail_id": b["id"]}  # fmt: skip
    r = admin.post("/api/ivr", json=body)
    assert r.status_code == 201, r.text
    ivr = r.json()
    assert admin.post("/api/ivr", json={**body, "name": "Д"}).status_code == 409
    dup = {**body, "number": "1501", "name": "Д", "options": [body["options"][0]] * 2}
    assert admin.post("/api/ivr", json=dup).status_code == 422
    # вход в меню: приветствие и параметры чтения цифр
    v = route(admin, "internal", ["1002", "1500", "u1"])
    assert v["NODUS_ACTION"] == "ivr" and v["NODUS_IVR"] == str(ivr["id"])
    assert v["NODUS_IVR_SOUND"].endswith(f"/{sid}") and v["NODUS_IVR_LEN"] == "1"
    iid = str(ivr["id"])
    assert route(admin, "ivr", [iid, "1", "0"])["NODUS_T1"] == "PJSIP/1001"
    assert route(admin, "ivr", [iid, "2", "0"])["NODUS_ACTION"] == "queue"
    assert route(admin, "ivr", [iid, "9", "0"])["NODUS_ACTION"] == "reject"
    again = route(admin, "ivr", [iid, "", "0"])  # молчание → повтор
    assert again["NODUS_ACTION"] == "ivr_retry" and again["NODUS_TRY"] == "1"
    assert route(admin, "ivr", [iid, "7", "0"])["NODUS_ACTION"] == "ivr_retry"  # нет такой клавиши
    last = route(admin, "ivr", [iid, "", "1"])  # попытки закончились → «если нет выбора»
    assert last["NODUS_ACTION"] == "dial" and last["NODUS_T1"] == "PJSIP/1002"
    # нельзя удалить то, что нужно меню
    assert "меню IVR «Меню»" in admin.delete(f"/api/queues/{q['id']}").json()["detail"]
    # учёт антифрода не затирается ответом меню
    assert "NODUS_ATTEMPT" not in route(admin, "ivr", [iid, "1", "0"])


def test_ivr_extension_dial_and_inbound_route(admin):
    a = mk_ext(admin, "1001", "Иванов")
    ivr = admin.post("/api/ivr", json={"number": "1500", "name": "Меню",
                     "allow_extension_dial": True, "retries": 0}).json()  # fmt: skip
    iid = str(ivr["id"])
    assert route(admin, "internal", ["1001", "1500", "u"])["NODUS_IVR_LEN"] == "6"
    assert route(admin, "ivr", [iid, "1001", "0"])["NODUS_T1"] == "PJSIP/1001"
    assert route(admin, "ivr", [iid, "5555", "0"])["NODUS_ACTION"] == "reject"
    r = admin.post("/api/inbound-routes", json={"pattern": "5551234", "dest_type": "ivr",
                   "dest_id": ivr["id"]})  # fmt: skip
    assert r.status_code == 201 and r.json()["destination"].startswith("Меню IVR 1500")
    assert admin.delete(f"/api/ivr/{ivr['id']}").status_code == 409
    v = route(admin, "incoming", ["", "89001112233", "5551234", "u2"])
    assert v["NODUS_ACTION"] == "ivr"
    assert a  # добавочный создан


def test_schedule_can_point_to_queue(admin):
    q = admin.post("/api/queues", json={"number": "1400", "name": "Поддержка"}).json()
    s = admin.post(
        "/api/schedules", json={"name": "Офис", "main_type": "queue", "main_id": q["id"]}
    )
    assert s.status_code == 201, s.text
    assert "расписание «Офис»" in admin.delete(f"/api/queues/{q['id']}").json()["detail"]


def test_plan_vars_queue_and_ivr():
    v = agi.plan_vars(
        {"action": "queue", "steps": [], "queue": {"name": "nodus-1", "max_wait": 30}}
    )
    assert v["NODUS_QUEUE"] == "nodus-1" and v["NODUS_QWAIT"] == "30"
    assert asterisk_sync.queue_name(5) == "nodus-5"
