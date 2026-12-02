from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from nodus import agi_server, clock
from nodus import conference_planner as planner
from nodus.models import Cdr, Recording
from tests.helpers import login, make_user
from tests.test_conference import member, mk_ext, mk_room

pytest_plugins = ("tests.test_conference",)


def setup_template(admin):
    a = mk_ext(admin, "1001")
    b = mk_ext(admin, "1002")
    room = mk_room(admin)
    body = {"name": "Совещание", "room_id": room["id"], "member_ids": [a["id"], b["id"]]}
    res = admin.post("/api/conference-templates", json=body)
    assert res.status_code == 201, res.text
    return room, body, res.json()


def test_template_start_deduplicates_and_history_tracks_calls(admin, ami):
    room, body, template = setup_template(admin)
    url = f"/api/conference-templates/{template['id']}"
    assert admin.post(url + "/start").json() == {"called": 2, "already_in": 0, "failed": 0}
    assert admin.post(url + "/start").json() == {"called": 0, "already_in": 2, "failed": 0}
    assert len(ami.calls) == 2
    history = admin.get("/api/conference-history").json()
    assert history["total"] == 1 and len(history["items"][0]["calls"]) == 2
    assert history["items"][0]["title"] == "Совещание"
    assert ami.calls[0]["ChannelId"].startswith("nodus-conf-")
    body["name"] = "Новое название"
    assert admin.put(url, json=body).json()["name"] == "Новое название"
    assert admin.get("/api/conference-history?room_id=999").json()["total"] == 0


def test_template_validation_and_deleted_extension(admin, ami):
    room, body, template = setup_template(admin)
    for changes in ({"member_ids": []}, {"member_ids": [999]}, {"name": " "}, {"room_id": 999}):
        assert admin.post("/api/conference-templates", json={**body, **changes}).status_code in (
            404,
            422,
        )
    assert admin.delete(f"/api/extensions/{body['member_ids'][0]}").status_code == 200
    assert admin.post(f"/api/conference-templates/{template['id']}/start").status_code == 422
    assert not ami.calls


def test_invite_limit_and_room_lock(admin, ami):
    room, body, template = setup_template(admin)
    url = f"/api/conference-rooms/{room['id']}"
    with admin.engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(207004, :rid)"), {"rid": room["id"]})
        try:
            assert (
                admin.post(
                    url + "/invite-members", json={"member_ids": body["member_ids"]}
                ).status_code
                == 409
            )
            assert admin.post(url + "/end").status_code == 409
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(207004, :rid)"), {"rid": room["id"]})
    ami.members = [member("1003"), member("1004")]
    with Session(admin.engine) as db:
        from nodus.models import ConferenceRoom

        db.get(ConferenceRoom, room["id"]).max_participants = 2
        db.commit()
    assert (
        admin.post(url + "/invite-members", json={"member_ids": body["member_ids"]}).status_code
        == 409
    )
    assert not ami.calls


def test_mute_audience_preserves_leader_and_existing_mute(admin, ami):
    room = mk_room(admin)
    ami.members = [member("1001", admin=True), member("1002", muted=True), member("1003")]
    assert admin.post(f"/api/conference-rooms/{room['id']}/mute-audience").json() == {
        "changed": 1,
        "failed": 0,
    }
    assert ami.actions == [("ConfbridgeMute", {"Conference": "1700", "Channel": "PJSIP/1003-0001"})]


def test_end_cancels_only_owned_pending_and_blocks_late_join(admin, ami, monkeypatch):
    room, body, template = setup_template(admin)
    admin.post(f"/api/conference-templates/{template['id']}/start")
    with Session(admin.engine) as db:
        cdrs = list(db.scalars(select(Cdr).order_by(Cdr.id)))
        ids = [c.id for c in cdrs]
        uniqueid = cdrs[0].uniqueid
    original = ami.action_list

    async def channels(name, **fields):
        if name == "CoreShowChannels":
            return [
                {"Channel": "PJSIP/1001-owned", "Uniqueid": uniqueid},
                {"Channel": "PJSIP/1001-other-call", "Uniqueid": "unrelated"},
            ]
        return await original(name, **fields)

    monkeypatch.setattr(ami, "action_list", channels)
    assert admin.post(f"/api/conference-rooms/{room['id']}/end").status_code == 200
    assert ("Hangup", {"Channel": "PJSIP/1001-owned"}) in ami.actions
    assert not any(f.get("Channel") == "PJSIP/1001-other-call" for _, f in ami.actions)
    with Session(admin.engine) as db:
        for cid in ids:
            assert agi_server.handle_route(db, "confcheck", [str(cid)])["NODUS_CONF_ALLOWED"] == "0"
            assert db.get(Cdr, cid).disposition == "rejected"


def test_schedule_executes_once_without_browser(admin, ami, fake_clock):
    room, body, template = setup_template(admin)
    payload = {
        "template_id": template["id"],
        "next_run_at": (clock.utcnow() + timedelta(minutes=1)).isoformat(),
        "timezone": "Asia/Yekaterinburg",
    }
    res = admin.post("/api/conference-schedules", json=payload)
    assert res.status_code == 201, res.text
    fake_clock.advance(61)
    assert planner.tick(admin.engine) == 1
    assert planner.tick(admin.engine) == 0
    assert len(ami.calls) == 2
    job = admin.get("/api/conference-schedules").json()[0]
    assert not job["enabled"] and "Приглашений: 2" in job["last_note"]
    assert admin.get("/api/conference-history").json()["items"][0]["source"] == "schedule"
    assert admin.delete(f"/api/conference-templates/{template['id']}").status_code == 200
    assert not admin.get("/api/conference-schedules").json()
    assert admin.get("/api/conference-history").json()["total"] == 1


def test_schedule_late_skips_and_advances_repeat(admin, ami, fake_clock):
    room, body, template = setup_template(admin)
    payload = {
        "template_id": template["id"],
        "next_run_at": (clock.utcnow() + timedelta(seconds=60)).isoformat(),
        "timezone": "UTC",
        "recurrence": "daily",
    }
    assert admin.post("/api/conference-schedules", json=payload).status_code == 201
    fake_clock.advance(901)
    assert planner.tick(admin.engine) == 1 and not ami.calls
    job = admin.get("/api/conference-schedules").json()[0]
    assert job["enabled"] and datetime.fromisoformat(job["next_run_at"]) > clock.utcnow()
    assert admin.get("/api/conference-history").json()["items"][0]["state"] == "missed"


def test_schedule_timezone_and_invalid_dates(admin, ami, fake_clock):
    room, body, template = setup_template(admin)
    tomorrow = (
        (clock.utcnow() + timedelta(days=1))
        .astimezone(__import__("zoneinfo").ZoneInfo("Asia/Yekaterinburg"))
        .replace(tzinfo=None)
    )
    payload = {
        "template_id": template["id"],
        "next_run_at": tomorrow.isoformat(),
        "timezone": "Asia/Yekaterinburg",
        "recurrence": "weekly",
    }
    r = admin.post("/api/conference-schedules", json=payload)
    assert r.status_code == 201, r.text
    assert (
        datetime.fromisoformat(r.json()["next_run_at"]).astimezone(UTC).hour
        == (tomorrow.hour - 5) % 24
    )
    for changes in (
        {"timezone": "Not/A_Zone"},
        {"next_run_at": "2020-01-01T00:00"},
        {"recurrence": "invalid"},
    ):
        assert (
            admin.post("/api/conference-schedules", json={**payload, **changes}).status_code == 422
        )


def test_schedule_ami_failure_is_not_retried(admin, ami, fake_clock):
    room, body, template = setup_template(admin)
    admin.post(
        "/api/conference-schedules",
        json={
            "template_id": template["id"],
            "next_run_at": (clock.utcnow() + timedelta(seconds=10)).isoformat(),
            "timezone": "UTC",
        },
    )
    ami.down = True
    fake_clock.advance(11)
    assert planner.tick(admin.engine) == 1
    assert planner.tick(admin.engine) == 0
    assert admin.get("/api/conference-history").json()["items"][0]["state"] == "failed"


def test_weekly_preserves_wall_time_across_dst():
    at = datetime(2027, 3, 21, 8, tzinfo=UTC)  # 09:00 Berlin before summer time
    after = planner.next_time(at, "weekly", "Europe/Berlin", at + timedelta(seconds=10))
    assert after == datetime(2027, 3, 28, 7, tzinfo=UTC)


def test_history_recordings_permissions_and_phone_entry(admin, ami):
    from nodus.models import ConferenceLeg
    from tests.test_conference import route

    mk_ext(admin, "1001")
    mk_room(admin)
    route(admin, "internal", ["1001", "1700", "phone-u1"])
    with Session(admin.engine) as db:
        c = db.scalar(select(Cdr).where(Cdr.uniqueid == "phone-u1"))
        assert db.get(ConferenceLeg, c.id)
        db.add(Recording(cdr_id=c.id, node="test", path="/not-returned.wav", format="wav"))
        db.commit()
    history = admin.get("/api/conference-history").json()["items"][0]
    assert history["source"] == "phone" and history["calls"][0]["recording_id"]
    make_user(admin.engine, "conf", role="conference_operator")
    login(admin, "conf")
    assert admin.get("/api/conference-directory").status_code == 200
    no_audio = admin.get("/api/conference-history").json()["items"][0]
    assert no_audio["calls"][0]["recording_id"] is None
    assert admin.get("/api/recordings/1/audio").status_code == 403


def test_unprivileged_cannot_schedule_or_read_history(client, fake_clock):
    make_user(client.engine, "plain", role="operator")
    login(client, "plain")
    for path in (
        "conference-directory",
        "conference-templates",
        "conference-schedules",
        "conference-history",
    ):
        assert client.get("/api/" + path).status_code == 403


def test_configuration_roundtrip_keeps_templates_but_disables_auto_calls(admin, ami):
    from nodus import config_service
    from nodus.models import ConferenceSchedule, ConferenceTemplate

    room, body, template = setup_template(admin)
    response = admin.post(
        "/api/conference-schedules",
        json={
            "template_id": template["id"],
            "next_run_at": (clock.utcnow() + timedelta(days=1)).isoformat(),
            "timezone": "UTC",
            "recurrence": "daily",
        },
    )
    assert response.status_code == 201
    with Session(admin.engine) as db:
        payload = config_service.export_payload(db)
        config_service.apply(db, payload)
        db.commit()
        assert db.scalar(select(ConferenceTemplate)).member_ids == body["member_ids"]
        assert not db.scalar(select(ConferenceSchedule)).enabled
    assert not ami.calls


def test_migration_roundtrip_preserves_existing_call_data(migrated_engine):
    from alembic import command
    from sqlalchemy import inspect

    from tests.conftest import alembic_config

    with Session(migrated_engine) as db:
        row = Cdr(direction="internal", caller="7000", callee="6000")
        db.add(row)
        db.commit()
        cid = row.id
    config = alembic_config(str(migrated_engine.url))
    command.downgrade(config, "0069")
    assert "conference_runs" not in inspect(migrated_engine).get_table_names()
    with Session(migrated_engine) as db:
        assert db.get(Cdr, cid).caller == "7000"
    command.upgrade(config, "head")
    assert "conference_runs" in inspect(migrated_engine).get_table_names()


def test_recent_invite_marked_offline_is_still_cancelled(admin, ami):
    room, body, template = setup_template(admin)
    admin.post(f"/api/conference-templates/{template['id']}/start")
    # Фоновое определение доступности может пометить CDR раньше завершения Originate.
    admin.get(f"/api/conference-rooms/{room['id']}/live")
    assert admin.post(f"/api/conference-rooms/{room['id']}/end").status_code == 200
    with Session(admin.engine) as db:
        for c in db.scalars(select(Cdr)):
            assert (
                agi_server.handle_route(db, "confcheck", [str(c.id)])["NODUS_CONF_ALLOWED"] == "0"
            )


def test_partial_originate_rejection_is_visible_and_not_in_progress(admin, ami, monkeypatch):
    room, body, template = setup_template(admin)

    async def reject_second(**fields):
        ami.calls.append(fields)
        return len(ami.calls) == 1

    monkeypatch.setattr(ami, "originate_queued", reject_second)
    result = admin.post(f"/api/conference-templates/{template['id']}/start").json()
    assert result == {"called": 1, "already_in": 0, "failed": 1}
    with Session(admin.engine) as db:
        rows = list(db.scalars(select(Cdr).order_by(Cdr.id)))
        assert rows[0].ended_at is None and rows[1].disposition == "failed"
        assert rows[1].ended_at is not None


def test_recording_follows_first_actual_answer_not_first_invitation(admin, ami):
    from nodus.models import ConferenceRoom

    room, body, template = setup_template(admin)
    with Session(admin.engine) as db:
        db.get(ConferenceRoom, room["id"]).record = True
        db.commit()
    admin.post(f"/api/conference-templates/{template['id']}/start")
    with Session(admin.engine) as db:
        calls = list(db.scalars(select(Cdr).order_by(Cdr.id)))
        # Первый приглашённый не ответил. Второй должен получить путь записи при входе.
        second = planner.check_join(db, calls[1].id)
        assert second["NODUS_CONF_ALLOWED"] == "1"
        assert second["NODUS_REC"].endswith(f"/{calls[1].id}.wav")
        ami.members = [member("1002")]
        assert planner.check_join(db, calls[0].id)["NODUS_REC"] == ""


def test_phone_entry_does_not_reserve_an_extra_seat_for_room_number(admin, ami):
    from nodus.models import ConferenceRoom
    from tests.test_conference import route

    room, body, template = setup_template(admin)
    mk_ext(admin, "1003")
    with Session(admin.engine) as db:
        db.get(ConferenceRoom, room["id"]).max_participants = 2
        db.commit()
    route(admin, "internal", ["1003", "1700", "seat-phone-u1"])
    ami.members = [member("1003")]
    result = admin.post(f"/api/conference-rooms/{room['id']}/call", json={"number": "1001"})
    assert result.status_code == 200, result.text
    assert result.json()["called"] == 1
