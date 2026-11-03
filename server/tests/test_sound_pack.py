import io
import shutil
import tarfile
import wave

import pytest
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from tests.test_media import admin, mk_ext, route, wav_bytes  # noqa: F401


def make_tar(files: dict[str, bytes], extra=None) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
        for ti in extra or []:
            tf.addfile(ti)
    return buf.getvalue()


PACK = {"digits/1.wav": wav_bytes(0.2), "vm-goodbye.wav": wav_bytes(0.2), "LICENSE.txt": b"CC"}


def test_install_status_language_and_delete(admin):  # noqa: F811
    st = admin.get("/api/sound-pack").json()
    assert st["installed"] is False and st["active"] is False
    r = admin.post("/api/sound-pack", content=make_tar(PACK))
    assert r.status_code == 201, r.text
    st = r.json()
    assert st["installed"] and st["files"] == 2 and st["license"] is True
    assert (admin.sounds / "lang" / "ru" / "digits" / "1.wav").is_file()
    assert admin.put("/api/sound-language", json={"language": "de"}).status_code == 422
    assert admin.put("/api/sound-language", json={"language": "ru"}).json()["active"] is True
    assert admin.delete("/api/sound-pack").status_code == 409  # пакет включён
    admin.put("/api/sound-language", json={"language": ""})
    assert admin.delete("/api/sound-pack").json()["installed"] is False


def test_language_requires_pack_and_reaches_the_call(admin):  # noqa: F811
    assert admin.put("/api/sound-language", json={"language": "ru"}).status_code == 409
    mk_ext(admin, "1001")
    mk_ext(admin, "1002")
    with Session(admin.engine) as db:
        assert "NODUS_LANG" not in agi.handle_route(db, "internal", ["1001", "1002", "u1"])
    admin.post("/api/sound-pack", content=make_tar(PACK))
    admin.put("/api/sound-language", json={"language": "ru"})
    with Session(admin.engine) as db:
        assert agi.handle_route(db, "internal", ["1001", "1002", "u2"])["NODUS_LANG"] == "ru"
    admin.put("/api/sound-language", json={"language": ""})
    with Session(admin.engine) as db:
        assert "NODUS_LANG" not in agi.handle_route(db, "internal", ["1001", "1002", "u3"])


def test_bad_archives_are_rejected(admin):  # noqa: F811
    assert admin.post("/api/sound-pack", content=b"not an archive").status_code == 422
    assert admin.post("/api/sound-pack", content=b"").status_code == 422
    assert admin.post("/api/sound-pack", content=make_tar({"readme.txt": b"x"})).status_code == 422
    evil = make_tar({"../evil.wav": wav_bytes(0.1)})
    assert admin.post("/api/sound-pack", content=evil).status_code == 422
    assert not (admin.sounds / "evil.wav").exists()
    link = tarfile.TarInfo("x.wav")
    link.type = tarfile.SYMTYPE
    link.linkname = "/etc/passwd"
    ok = make_tar(PACK, extra=[link])
    assert admin.post("/api/sound-pack", content=ok).status_code == 201  # ссылка пропущена
    assert not (admin.sounds / "lang" / "ru" / "x.wav").exists()


def test_new_pack_replaces_old(admin):  # noqa: F811
    admin.post("/api/sound-pack", content=make_tar(PACK))
    admin.post("/api/sound-pack", content=make_tar({"a.wav": wav_bytes(0.1)}))
    ru = admin.sounds / "lang" / "ru"
    assert (ru / "a.wav").is_file() and not (ru / "vm-goodbye.wav").exists()
    assert not [p for p in (admin.sounds / "lang").iterdir() if p.name.startswith(".")]


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="нет ffmpeg")
def test_upload_converts_other_formats(admin):  # noqa: F811
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x00\x00\x00" * 44100)
    r = admin.post("/api/sounds", params={"name": "Стерео"}, content=buf.getvalue())
    assert r.status_code == 201, r.text
    assert 900 <= r.json()["duration_ms"] <= 1100
    bad = admin.post("/api/sounds", params={"name": "Мусор"}, content=b"garbage-bytes" * 10)
    assert bad.status_code == 422


PACK2 = {"pbx-invalid.wav": wav_bytes(0.2), "pbx-busy.wav": wav_bytes(0.2),
         "digits/1.wav": wav_bytes(0.2)}  # fmt: skip


def test_pack_sounds_suggested_and_chosen_for_messages(admin):  # noqa: F811
    r = admin.get("/api/sound-pack/sounds").json()
    assert r["installed"] is False and r["names"] == []
    admin.post("/api/sound-pack", content=make_tar(PACK2))
    r = admin.get("/api/sound-pack/sounds").json()
    assert r["names"] == ["digits/1", "pbx-busy", "pbx-invalid"]
    assert r["suggest"] == {"invalid_number": "pbx-invalid", "busy": "pbx-busy", "error": ""}
    assert admin.put("/api/system-messages/pack", json={"busy": "нет-такого"}).status_code == 422
    assert admin.put("/api/system-messages/pack", json={"busy": "../x"}).status_code == 422
    out = admin.put("/api/system-messages/pack", json={"invalid_number": "pbx-invalid"}).json()
    assert out == {"invalid_number": "pbx-invalid", "busy": "", "error": ""}
    mk_ext(admin, "1001")
    base = admin.sounds / "lang" / "ru" / "pbx-invalid"
    v = route(admin, "internal", ["1001", "1999", "k1"])
    assert v["NODUS_ACTION"] == "reject" and v["NODUS_MSG"] == str(base)


def test_own_file_wins_over_pack_message(admin):  # noqa: F811
    from tests.test_media import upload

    admin.post("/api/sound-pack", content=make_tar(PACK2))
    admin.put("/api/system-messages/pack", json={"invalid_number": "pbx-invalid"})
    a = upload(admin, "Свой")
    admin.put("/api/system-messages", json={"invalid_number": a})
    mk_ext(admin, "1001")
    v = route(admin, "internal", ["1001", "1999", "k2"])
    assert v["NODUS_MSG"] == f"{admin.sounds}/{a}"


def test_pack_audio_is_confined_to_the_pack(admin):  # noqa: F811
    admin.post("/api/sound-pack", content=make_tar(PACK2))
    r = admin.get("/api/sound-pack/audio", params={"name": "pbx-busy"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    for bad in ("../../etc/passwd", "/etc/passwd", "pbx-nope", ""):
        assert admin.get("/api/sound-pack/audio", params={"name": bad}).status_code in (404, 422)


def test_sound_test_calls_only_existing_extensions(admin, monkeypatch):  # noqa: F811
    from nodus.routers import media

    calls = []

    async def fake(number, path):
        calls.append((number, path))
        return True

    monkeypatch.setattr(media, "_originate", fake)
    monkeypatch.setattr(media, "TEST_PAUSE_SECONDS", 0)
    admin.post("/api/sound-pack", content=make_tar(PACK2))
    mk_ext(admin, "1001")
    ok = admin.post("/api/sound-test", json={"number": "1001", "pack": "pbx-busy"})
    assert ok.status_code == 200, ok.text
    assert calls == [("1001", str(admin.sounds / "lang" / "ru" / "pbx-busy"))]
    for body in (
        {"number": "89270000000", "pack": "pbx-busy"},  # чужой номер: звонить нельзя
        {"number": "1001", "pack": "nope"},
        {"number": "1001", "sound_id": 999},
    ):
        assert admin.post("/api/sound-test", json=body).status_code == 422
    assert len(calls) == 1


def test_sound_test_is_rate_limited_and_needs_permission(admin, client, monkeypatch):  # noqa: F811
    from nodus.routers import media

    async def fake(number, path):
        return True

    monkeypatch.setattr(media, "_originate", fake)
    admin.post("/api/sound-pack", content=make_tar(PACK2))
    mk_ext(admin, "1001")
    body = {"number": "1001", "pack": "pbx-busy"}
    media._last_test.clear()
    assert admin.post("/api/sound-test", json=body).status_code == 200
    assert admin.post("/api/sound-test", json=body).status_code == 429


def test_moh_can_use_pack_sounds(admin):  # noqa: F811
    from tests.test_media import upload

    pack = {"pls-wait-connect-call.wav": wav_bytes(0.2), "moh/song.wav": wav_bytes(0.2),
            "vm-goodbye.gsm": b"x" * 10}  # fmt: skip
    admin.post("/api/sound-pack", content=make_tar(pack))
    r = admin.get("/api/sound-pack/sounds").json()
    assert r["suggest_moh"] == ["moh/song"]  # готовая музыка важнее фразы
    assert "vm-goodbye" not in r["wav_names"]
    assert admin.put("/api/moh", json={"pack_tracks": ["vm-goodbye"]}).status_code == 422
    assert admin.put("/api/moh", json={"pack_tracks": ["../x"]}).status_code == 422
    a = upload(admin, "Свой")
    out = admin.put("/api/moh", json={"sound_ids": [a], "pack_tracks": ["moh/song"]}).json()
    assert out["pack_tracks"] == ["moh/song"] and out["files"] == 2
    d = admin.sounds / "moh"
    assert (d / "02.wav").is_symlink() and (d / "02.wav").resolve().name == "song.wav"
    out = admin.put("/api/moh", json={"sound_ids": []}).json()  # пакетные треки не тронуты
    assert out["pack_tracks"] == ["moh/song"] and out["files"] == 1
