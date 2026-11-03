# ruff: noqa: F811
import os
import wave

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import clock
from nodus import voicemail_service as vs
from nodus.models import NotificationChannel, VoicemailMessage
from tests.helpers import login, make_user
from tests.test_media import admin, mk_ext  # noqa: F401


def route(c, name, args):
    with Session(c.engine) as db:
        return agi.handle_route(db, name, args)


def make_wav(path, seconds=2.0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x10\x00" * int(8000 * seconds))


@pytest.fixture()
def vm(admin, tmp_path):
    admin.put("/api/settings/voicemail.dir", json={"value": str(tmp_path / "vm")})
    admin.vmdir = tmp_path / "vm"
    return admin


def enable(c, ext, **kw):
    body = {"enabled": True, "email": None, "attach": True, "greeting_sound_id": None}
    body.update(kw)
    r = c.put(f"/api/voicemail/boxes/{ext['id']}", json=body)
    assert r.status_code == 200, r.text


def test_box_validation_and_list(vm):
    e = mk_ext(vm, "1001")
    mk_ext(vm, "1002")
    assert (
        vm.put(f"/api/voicemail/boxes/{e['id']}", json={"enabled": True, "email": "x"}).status_code
        == 422
    )
    assert (
        vm.put(
            f"/api/voicemail/boxes/{e['id']}", json={"enabled": True, "greeting_sound_id": 99}
        ).status_code
        == 422
    )
    assert vm.put("/api/voicemail/boxes/9999", json={"enabled": True}).status_code == 404
    enable(vm, e, email="a@b.ru")
    rows = {r["number"]: r for r in vm.get("/api/voicemail/boxes").json()}
    assert rows["1001"]["enabled"] and rows["1001"]["email"] == "a@b.ru"
    assert not rows["1002"]["enabled"]
    assert vm.put("/api/settings/voicemail.keep_days", json={"value": 0}).status_code == 422


def test_plan_gets_voicemail_when_enabled(vm):
    e = mk_ext(vm, "1001")
    mk_ext(vm, "1002")
    v = route(vm, "internal", ["1002", "1001", "u1"])
    assert "NODUS_VM" not in v
    enable(vm, e)
    v = route(vm, "internal", ["1002", "1001", "u2"])
    assert v["NODUS_VM"] == "1001" and v["NODUS_VM_MAX"] == "120"
    assert v["NODUS_VM_FILE"].startswith(str(vm.vmdir / "1001") + "/")
    # звонок на группу вызова ящик не получает
    enable(vm, e, enabled=False)
    assert "NODUS_VM" not in route(vm, "internal", ["1002", "1001", "u3"])


def test_register_listen_delete(vm):
    e = mk_ext(vm, "1001")
    enable(vm, e)
    f = vm.vmdir / "1001" / "a.wav"
    make_wav(f, 2.0)
    route(vm, "voicemail", ["1001", str(f), "1002", "Иван"])
    msgs = vm.get("/api/voicemail/messages").json()
    assert len(msgs) == 1 and msgs[0]["caller"] == "1002" and msgs[0]["seconds"] == 2
    assert msgs[0]["new"] is True
    mid = msgs[0]["id"]
    r = vm.get(f"/api/voicemail/messages/{mid}/audio")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert vm.get("/api/voicemail/messages?only_new=true").json() == []
    assert vm.post(f"/api/voicemail/messages/{mid}/unread").status_code == 200
    assert vm.get("/api/voicemail/boxes").json()[0]["new"] == 1
    assert vm.delete(f"/api/voicemail/messages/{mid}").status_code == 200
    assert not f.exists() and vm.get("/api/voicemail/messages").json() == []
    assert vm.delete(f"/api/voicemail/messages/{mid}").status_code == 404


def test_register_rejects_bad_files(vm, tmp_path):
    e = mk_ext(vm, "1001")
    enable(vm, e)
    short = vm.vmdir / "1001" / "s.wav"
    make_wav(short, 0.2)
    route(vm, "voicemail", ["1001", str(short), "1002", ""])
    assert not short.exists()
    outside = tmp_path / "x.wav"
    make_wav(outside, 2)
    route(vm, "voicemail", ["1001", str(outside), "1002", ""])
    route(vm, "voicemail", ["1001", str(vm.vmdir / "1001" / "none.wav"), "1002", ""])
    route(vm, "voicemail", ["9999", str(outside), "1002", ""])
    assert vm.get("/api/voicemail/messages").json() == [] and outside.exists()


def test_email_and_purge(vm):
    e = mk_ext(vm, "1001")
    enable(vm, e, email="boss@example.ru")
    f = vm.vmdir / "1001" / "m.wav"
    make_wav(f, 2)
    route(vm, "voicemail", ["1001", str(f), "1002", "Иван"])
    sent = []

    with Session(vm.engine) as db:
        assert vs.send_pending(db, lambda ch, msg: sent.append(msg)) == {"sent": 0, "failed": 0}
        db.add(
            NotificationChannel(
                name="mail",
                kind="email",
                enabled=True,
                min_level="info",
                config={
                    "host": "h",
                    "port": 25,
                    "security": "none",
                    "from": "pbx@example.ru",
                    "to": ["a@b.ru"],
                },
            )
        )
        db.commit()

        def boom(ch, msg):
            raise OSError("нет связи")

        assert vs.send_pending(db, boom) == {"sent": 0, "failed": 1}
        m = db.scalar(select(VoicemailMessage))
        assert m.email_attempts == 1 and "нет связи" in m.email_error
        assert vs.send_pending(db, lambda ch, msg: sent.append(msg)) == {"sent": 1, "failed": 0}
        assert vs.send_pending(db, lambda ch, msg: sent.append(msg)) == {"sent": 0, "failed": 0}
    msg = sent[0]
    assert msg["To"] == "boss@example.ru" and "Иван" in msg["Subject"]
    assert len(list(msg.iter_attachments())) == 1
    with Session(vm.engine) as db:
        m = db.scalar(select(VoicemailMessage))
        m.created_at = clock.utcnow().replace(year=2020)
        db.commit()
        assert vs.purge(db) == 1
    assert not f.exists()


def test_permissions(vm):
    e = mk_ext(vm, "1001")
    enable(vm, e)
    make_user(vm.engine, "oper", role="operator")
    vm.post("/api/auth/logout")
    assert login(vm, "oper").status_code == 200
    assert vm.get("/api/voicemail/messages").status_code == 403
    assert vm.delete("/api/voicemail/messages/1").status_code == 403
    assert vm.put(f"/api/voicemail/boxes/{e['id']}", json={"enabled": True}).status_code == 403
