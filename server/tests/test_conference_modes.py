from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import conference_planner as planner
from nodus import sound_pack
from nodus.models import Cdr, ConferenceGroupMember, ConferenceTemplate
from tests.test_conference import mk_ext, mk_room

pytest_plugins = ("tests.test_conference",)


def make_group(admin):
    a, b = mk_ext(admin, "1001"), mk_ext(admin, "1002")
    room = mk_room(admin, moderator_ids=[a["id"]])
    body = {"name": "Планёрка", "member_ids": [a["id"], b["id"]], "muted_member_ids": [a["id"]]}
    group = admin.post("/api/conference-groups", json=body)
    assert group.status_code == 201, group.text
    return room, body, group.json()


def test_group_modes_reach_ami_and_join_even_for_moderator(admin, ami):
    room, body, group = make_group(admin)
    assert [m["start_muted"] for m in group["members"]] == [True, False]
    admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": group["id"]})
    assert "NODUS_START_MUTED=1" in ami.calls[0]["Variable"]
    assert "NODUS_PROFILE=moderator_user" in ami.calls[0]["Variable"]
    assert "NODUS_START_MUTED=0" in ami.calls[1]["Variable"]
    with Session(admin.engine) as db:
        rows = list(db.scalars(select(Cdr).order_by(Cdr.id)))
        assert planner.check_join(db, rows[0].id)["NODUS_START_MUTED"] == "1"
        assert planner.check_join(db, rows[1].id)["NODUS_START_MUTED"] == "0"


def test_group_mode_edit_and_reject_foreign_muted_member(admin, ami):
    room, body, group = make_group(admin)
    url = f"/api/conference-groups/{group['id']}"
    response = admin.put(url, json={**body, "muted_member_ids": [body["member_ids"][1]]})
    assert [m["start_muted"] for m in response.json()["members"]] == [False, True]
    assert admin.put(url, json={**body, "muted_member_ids": [999]}).status_code == 422
    assert admin.get("/api/conference-groups").json()[0]["members"][1]["start_muted"]


def test_older_client_does_not_clear_existing_initial_modes(admin, ami):
    room, body, group = make_group(admin)
    old_body = {"name": "Новое название", "member_ids": body["member_ids"]}
    result = admin.put(f"/api/conference-groups/{group['id']}", json=old_body)
    assert result.json()["members"][0]["start_muted"]
    template = admin.post("/api/conference-templates", json={**body, "room_id": room["id"]}).json()
    result = admin.put(
        f"/api/conference-templates/{template['id']}", json={**old_body, "room_id": room["id"]}
    )
    assert result.json()["muted_member_ids"] == body["muted_member_ids"]


def test_redial_keeps_mode_and_explicit_single_invite_can_override(admin, ami, fake_clock):
    room, body, group = make_group(admin)
    url = f"/api/conference-rooms/{room['id']}"
    admin.post(url + "/invite", json={"group_id": group["id"]})
    fake_clock.advance(31)
    admin.post(url + "/call", json={"number": "1001"})
    assert "NODUS_START_MUTED=1" in ami.calls[-1]["Variable"]
    fake_clock.advance(31)
    admin.post(url + "/call", json={"number": "1001", "start_muted": False})
    assert "NODUS_START_MUTED=0" in ami.calls[-1]["Variable"]


def test_template_and_scheduled_run_keep_mute_modes(admin, ami, fake_clock):
    from datetime import timedelta

    from nodus import clock

    room, body, group = make_group(admin)
    template = admin.post("/api/conference-templates", json={**body, "room_id": room["id"]}).json()
    assert template["muted_member_ids"] == body["muted_member_ids"]
    admin.post(
        "/api/conference-schedules",
        json={
            "template_id": template["id"],
            "next_run_at": (clock.utcnow() + timedelta(seconds=10)).isoformat(),
            "timezone": "UTC",
        },
    )
    fake_clock.advance(11)
    planner.tick(admin.engine)
    assert "NODUS_START_MUTED=1" in ami.calls[0]["Variable"]


def test_portal_invitation_gets_selected_russian_language_at_join(admin, ami, monkeypatch):
    room, body, group = make_group(admin)
    admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": group["id"]})
    monkeypatch.setattr(sound_pack, "language", lambda db: "ru")
    monkeypatch.setattr(sound_pack, "has_files", lambda db: True)
    with Session(admin.engine) as db:
        cid = db.scalar(select(Cdr.id).order_by(Cdr.id))
        assert planner.check_join(db, cid)["NODUS_LANG"] == "ru"
        monkeypatch.setattr(sound_pack, "language", lambda db: "")
        assert planner.check_join(db, cid)["NODUS_LANG"] == ""
    dialplan = (
        Path(__file__).resolve().parents[2] / "deploy/asterisk/extensions.conf.tpl"
    ).read_text(encoding="utf-8")
    conf = dialplan.split("exten => confgo,1,Answer()", 1)[1].split("exten => h,1", 1)[0]
    assert conf.index("/confcheck") < conf.index("Set(CHANNEL(language)=${NODUS_LANG})")
    assert "Set(CONFBRIDGE(bridge,language)=${CHANNEL(language)})" in conf
    assert "Set(CONFBRIDGE(user,template)=" in conf
    assert "Set(CONFBRIDGE(user,startmuted)=" in conf
    assert "ConfBridge(${NODUS_ROOM})" in conf


def test_export_keeps_modes_and_older_export_imports_with_open_mics(admin, ami):
    from nodus import config_service

    room, body, group = make_group(admin)
    admin.post("/api/conference-templates", json={**body, "room_id": room["id"]})
    with Session(admin.engine) as db:
        payload = config_service.export_payload(db)
        config_service.apply(db, payload)
        db.commit()
        assert db.scalar(
            select(ConferenceGroupMember).order_by(ConferenceGroupMember.extension_id)
        ).start_muted
        assert db.scalar(select(ConferenceTemplate)).muted_member_ids == body["muted_member_ids"]
        for row in payload["sections"]["conference_group_members"]:
            row.pop("start_muted")
        for row in payload["sections"]["conference_templates"]:
            row.pop("muted_member_ids")
        config_service.apply(db, payload)
        db.commit()
        db.expire_all()
        assert not any(r.start_muted for r in db.scalars(select(ConferenceGroupMember)))
        assert db.scalar(select(ConferenceTemplate)).muted_member_ids == []


def test_0071_migration_roundtrip_preserves_group_members(admin, ami):
    from alembic import command
    from sqlalchemy import text

    from tests.conftest import alembic_config

    room, body, group = make_group(admin)
    config = alembic_config(str(admin.engine.url))
    command.downgrade(config, "0070")
    with admin.engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM conference_group_members")) == 2
    command.upgrade(config, "head")
    assert not any(
        m["start_muted"] for m in admin.get("/api/conference-groups").json()[0]["members"]
    )
