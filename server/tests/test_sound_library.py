from sqlalchemy.orm import Session

from nodus import media_service as ms
from nodus import sound_library as lib
from tests.helpers import login, make_user
from tests.test_media import admin as admin
from tests.test_media import wav_bytes


def pack(admin):
    root = admin.sounds / "lang" / "ru"
    root.mkdir(parents=True, exist_ok=True)
    (root / "conf-muted.wav").write_bytes(wav_bytes())
    (root / "custom.wav").write_bytes(wav_bytes())
    (root / "core-sounds-ru.txt").write_text(
        "custom: Проверочный текст из пакета", encoding="utf-8"
    )
    return root


def test_catalog_all_files_and_metadata(admin):
    pack(admin)
    data = admin.get("/api/sound-library").json()
    assert len(data["events"]) > 35
    assert any(
        i["value"] == "pack:custom" and i["description"] == "Проверочный текст из пакета"
        for i in data["items"]
    ), data
    assert data["assignments"]["busy"] == ""


def test_assign_validate_reset_and_runtime(admin):
    root = pack(admin)
    response = admin.put(
        "/api/sound-library",
        json={
            "assignments": {
                "conf.muted": "pack:conf-muted",
                "busy": "pack:custom",
                "queue.thankyou": "pack:custom",
            }
        },
    )
    assert response.status_code == 200, response.text
    with Session(admin.engine) as db:
        assert lib.selected(db, "conf.muted").endswith("conf-muted")
        assert ms.message_base(db, "busy", 0).endswith("custom")
        from nodus.asterisk_sync import queue_sounds

        assert queue_sounds(db)["queue_thankyou"].endswith("custom")
    before = admin.get("/api/sound-library").json()["assignments"]
    for values in (
        {"invalid": "pack:custom"},
        {"busy": "silent"},
        {"conf.muted": "pack:../x"},
        {"busy": "own:99999"},
    ):
        assert admin.put("/api/sound-library", json={"assignments": values}).status_code == 422
    assert admin.get("/api/sound-library").json()["assignments"] == before
    (root / "custom.wav").unlink()
    assert admin.get("/api/sound-library").json()["missing"]
    assert (
        admin.put(
            "/api/sound-library", json={"assignments": {"busy": "", "queue.thankyou": ""}}
        ).status_code
        == 200
    )
    with Session(admin.engine) as db:
        assert ms.message_base(db, "busy", 0) == ""


def test_preview_and_import(admin):
    pack(admin)
    r = admin.get("/api/sound-pack/audio", params={"name": "custom"})
    assert r.status_code == 200 and r.content.startswith(b"RIFF")
    r = admin.post("/api/sound-library/import", params={"name": "custom"})
    assert r.status_code == 201, r.text
    assert (
        admin.put(
            "/api/sound-library", json={"assignments": {"vm_greeting": f"own:{r.json()['id']}"}}
        ).status_code
        == 200
    )
    assert admin.delete(f"/api/sounds/{r.json()['id']}").status_code == 409


def test_library_permission(client, fake_clock):
    make_user(client.engine, "viewer", role="operator")
    login(client, "viewer")
    assert client.get("/api/sound-library").status_code == 403
    assert client.put("/api/sound-library", json={"assignments": {}}).status_code == 403
    assert client.post("/api/sound-library/import?name=x").status_code == 403


def test_conference_and_call_variables(admin):
    pack(admin)
    assert (
        admin.put(
            "/api/sound-library",
            json={"assignments": {"conf.muted": "pack:custom", "no_answer": "pack:custom"}},
        ).status_code
        == 200
    )
    with Session(admin.engine) as db:
        plan = {"action": "dial", "steps": []}
        ms.attach_messages(db, plan, internal_caller=True)
        from nodus.agi_server import plan_vars

        assert plan_vars(plan)["NODUS_MSG_NO_ANSWER"].endswith("custom")
    from pathlib import Path

    template = (Path(__file__).parents[2] / "deploy/asterisk/extensions.conf.tpl").read_text()
    assert "CONFBRIDGE(bridge,sound_muted)=${NODUS_CF_MUTED}" in template
    assert "${NODUS_MSG_NO_ANSWER},noanswer" in template


def test_periodic_queue_configuration(admin):
    pack(admin)
    r=admin.put('/api/sound-library',json={'assignments':{'queue.periodic':'pack:custom'},'periodic_seconds':45})
    assert r.status_code==200,r.text
    with Session(admin.engine) as db:
        from nodus.asterisk_sync import queue_sounds
        value=queue_sounds(db)
        assert value['periodic_announce'].endswith('custom')
        assert value['periodic_announce_frequency']==45
    assert admin.put('/api/sound-library',json={'assignments':{},'periodic_seconds':1}).status_code==422

def test_nonwav_preview_rebuilds_stream_header(tmp_path,monkeypatch):
    import struct
    from types import SimpleNamespace

    from nodus.routers import media
    from nodus.routers.queues import check_wav
    source=tmp_path/'voice.ulaw'
    source.write_bytes(b'raw')
    data=wav_bytes(0.2)
    data=data.replace(b'data'+struct.pack('<I',3200),b'data'+b'\xff'*4)
    monkeypatch.setattr(media.shutil,'which',lambda name:'ffmpeg-test')
    import subprocess
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        return SimpleNamespace(stdout=data)
    monkeypatch.setattr(subprocess,'run',run)
    result=media.preview_wav(source)
    assert check_wav(result)==200
    assert 'mulaw' in calls[0] and 'file,pipe' in calls[0]
