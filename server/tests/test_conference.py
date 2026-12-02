import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import conference_service as cs
from nodus.ami import AmiError
from nodus.models import AuditLog, Cdr
from tests.helpers import login, login_admin, make_user


class FakeAmi:
    """Подменяет AMI: список участников комнаты и запись отправленных команд."""

    def __init__(self):
        self.members: list[dict] = []
        self.actions: list[tuple] = []
        self.calls: list[dict] = []
        self.down = False
        self.fail: set[str] = set()

    async def connect(self):
        if self.down:
            raise AmiError("Нет связи с Asterisk")

    async def close(self):
        pass

    async def action_list(self, name, **f):
        if name == "ConfbridgeList":
            if not self.members:
                raise AmiError("No active conferences.")
            return self.members
        return [
            {"Channel": m["Channel"], "Duration": m.get("Dur", "00:01:05")} for m in self.members
        ]

    async def action(self, name, **f):
        self.actions.append((name, f))
        if f.get("Channel") in self.fail:
            return {"Response": "Error", "Message": "Channel not found"}
        return {"Response": "Success"}

    async def originate_queued(self, **f):
        self.calls.append(f)
        return True


def member(num, name="", admin=False, muted=False, dur="00:01:05"):
    return {"Channel": f"PJSIP/{num}-0001", "CallerIDNum": num, "CallerIDName": name,
            "Admin": "Yes" if admin else "No", "Muted": "Yes" if muted else "No", "Dur": dur}  # fmt: skip


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    return client


@pytest.fixture()
def ami(monkeypatch):
    fake = FakeAmi()
    monkeypatch.setattr(cs, "ami_factory", lambda: fake)
    return fake


def mk_ext(c, number, name="Н"):
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def mk_room(c, **kw):
    body = {"number": "1700", "name": "Планёрка", **kw}
    r = c.post("/api/conference-rooms", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def route(c, name, args):
    with Session(c.engine) as db:
        v = agi.handle_route(db, name, args)
        return v


def test_room_moderators_pin_and_record_roundtrip(admin):
    a, b = mk_ext(admin, "1001", "Анна"), mk_ext(admin, "1002", "Борис")
    r = mk_room(
        admin, pin="1234", moderator_pin="9999", record=True, moderator_ids=[b["id"], a["id"]]
    )
    assert r["moderator_pin"] == "9999" and r["record"] is True
    assert [m["number"] for m in r["moderators"]] == ["1001", "1002"]
    r2 = admin.put(f"/api/conference-rooms/{r['id']}", json={"number": "1700", "name": "Планёрка",
                   "pin": "1234", "moderator_ids": [a["id"]]}).json()  # fmt: skip
    assert [m["number"] for m in r2["moderators"]] == ["1001"] and r2["record"] is False
    bad = admin.post("/api/conference-rooms", json={"number": "1701", "name": "Х",
                     "moderator_ids": [99999]})  # fmt: skip
    assert bad.status_code == 422
    assert admin.post("/api/conference-rooms", json={"number": "1702", "name": "Х",
                      "moderator_pin": "12"}).status_code == 422  # fmt: skip


def test_moderator_enters_without_pin_with_admin_profile(admin, ami):
    a, b = mk_ext(admin, "1001"), mk_ext(admin, "1002")
    mk_room(admin, pin="1234", moderator_pin="9999", moderator_ids=[a["id"]])
    v = route(admin, "internal", ["1001", "1700", "u1"])
    assert v["NODUS_ACTION"] == "conference" and v["NODUS_PIN"] == ""
    assert v["NODUS_MODPIN"] == "" and v["NODUS_PROFILE"] == "moderator_user"
    v = route(admin, "internal", ["1002", "1700", "u2"])
    assert v["NODUS_PIN"] == "1234" and v["NODUS_MODPIN"] == "9999"
    assert v["NODUS_PROFILE"] == "default_user"
    _ = b


def test_conference_recorded_once_by_first_joiner(admin, ami):
    mk_ext(admin, "1001"), mk_ext(admin, "1002")
    mk_room(admin, record=True)
    first = route(admin, "internal", ["1001", "1700", "u1"])
    assert first["NODUS_REC"].endswith(".wav") or first["NODUS_REC"].endswith(".mp3")
    ami.members = [member("1001")]  # конференция уже идёт: второй не записывает
    assert route(admin, "internal", ["1002", "1700", "u2"])["NODUS_REC"] == ""
    ami.members = []
    mk_room(admin, number="1701", name="Без записи")
    assert route(admin, "internal", ["1001", "1701", "u3"])["NODUS_REC"] == ""


def test_live_list_kick_mute_end(admin, ami):
    room = mk_room(admin)
    url = f"/api/conference-rooms/{room['id']}"
    assert admin.get(url + "/live").json()["participants"] == []  # комната пуста
    ami.members = [member("1001", "Анна", admin=True, dur="00:10:00"),
                   member("1002", "", muted=True, dur="00:00:30")]  # fmt: skip
    p = admin.get(url + "/live").json()["participants"]
    assert [x["number"] for x in p] == ["1001", "1002"]  # давно в комнате — первым
    assert p[0]["moderator"] is True and p[0]["seconds"] == 600 and p[0]["since"]
    assert p[1]["muted"] is True and p[1]["name"] == ""
    ch = p[1]["channel"]
    assert admin.post(url + "/kick", json={"channel": ch}).json() == {"kicked": 1}
    assert admin.post(url + "/mute", json={"channel": ch, "muted": False}).json() == {"changed": 1}
    assert admin.post(url + "/mute", json={"channel": ch, "muted": True}).status_code == 200
    names = [a[0] for a in ami.actions]
    assert names == ["ConfbridgeKick", "ConfbridgeUnmute", "ConfbridgeMute"]
    assert ami.actions[0][1] == {"Conference": "1700", "Channel": ch}
    assert admin.post(url + "/kick", json={"channel": "PJSIP/чужой-1"}).status_code == 404
    assert admin.post(url + "/end").json() == {"kicked": 2}
    with Session(admin.engine) as db:
        acts = [x.action for x in db.scalars(select(AuditLog))]
    assert "conference_kick" in acts and "conference_ended" in acts


def test_end_survives_members_that_left_by_themselves(admin, ami):
    room = mk_room(admin)
    url = f"/api/conference-rooms/{room['id']}"
    ami.members = [member("1001", admin=True), member("1002"), member("1003")]
    ami.fail = {"PJSIP/1002-0001"}  # уже ушёл, пока закрывали
    r = admin.post(url + "/end")
    assert r.status_code == 200 and r.json() == {"kicked": 2}
    kicked = [a[1]["Channel"] for a in ami.actions]
    assert kicked[-1] == "PJSIP/1001-0001"  # модератор последним


def test_live_unavailable_when_asterisk_down(admin, ami):
    room = mk_room(admin)
    ami.down = True
    r = admin.get(f"/api/conference-rooms/{room['id']}/live")
    assert r.status_code == 503 and "Asterisk" in r.json()["detail"]
    assert cs.is_active("1700") is False  # звонки в комнату от этого не ломаются


def test_groups_crud_and_invite(admin, ami):
    a, b, c3 = (mk_ext(admin, n) for n in ("1001", "1002", "1003"))
    room = mk_room(admin, record=True, moderator_ids=[a["id"]])
    g = admin.post("/api/conference-groups", json={"name": "Руководство",
                   "member_ids": [a["id"], b["id"], c3["id"]]})  # fmt: skip
    assert g.status_code == 201, g.text
    gid = g.json()["id"]
    assert [m["number"] for m in g.json()["members"]] == ["1001", "1002", "1003"]
    assert admin.post("/api/conference-groups", json={"name": "Руководство"}).status_code == 409
    assert (
        admin.post("/api/conference-groups", json={"name": "Х", "member_ids": [777]}).status_code
        == 422
    )
    ami.members = [member("1003")]  # третий уже в комнате: ему не звоним
    r = admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": gid})
    assert r.json() == {"called": 2, "already_in": 1, "failed": 0}
    assert [c["Channel"] for c in ami.calls] == ["PJSIP/1001", "PJSIP/1002"]
    v0 = ami.calls[0]
    assert v0["Context"] == "nodus-run" and v0["Exten"] == "confgo"
    assert "NODUS_ROOM=1700" in v0["Variable"] and "NODUS_PROFILE=moderator_user" in v0["Variable"]
    assert "NODUS_PROFILE=default_user" in ami.calls[1]["Variable"]
    assert not any(v.startswith("NODUS_REC=/") for v in ami.calls[0]["Variable"])  # уже идёт
    with Session(admin.engine) as db:
        rows = db.scalars(select(Cdr).where(Cdr.caller == "1700")).all()
    assert sorted(c.callee for c in rows) == ["1001", "1002"]


def test_invite_into_empty_room_records_via_first_invitee(admin, ami):
    a, b = mk_ext(admin, "1001"), mk_ext(admin, "1002")
    room = mk_room(admin, record=True)
    gid = admin.post(
        "/api/conference-groups", json={"name": "Г", "member_ids": [a["id"], b["id"]]}
    ).json()["id"]
    admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": gid})
    recs = [[v for v in c["Variable"] if v.startswith("NODUS_REC=")][0] for c in ami.calls]
    assert recs[0] != "NODUS_REC=" and recs[1] == "NODUS_REC="  # пишет один, первый


def test_group_update_delete_and_empty_group_invite(admin, ami):
    a = mk_ext(admin, "1001")
    room = mk_room(admin)
    gid = admin.post("/api/conference-groups", json={"name": "Г", "member_ids": [a["id"]]}).json()[
        "id"
    ]
    r = admin.put(f"/api/conference-groups/{gid}", json={"name": "Г2", "member_ids": []})
    assert r.json()["name"] == "Г2" and r.json()["members"] == []
    assert (
        admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": gid}).status_code
        == 409
    )
    assert (
        admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": 999}).status_code
        == 404
    )
    assert admin.delete(f"/api/conference-groups/{gid}").status_code == 200
    assert admin.get("/api/conference-groups").json() == []


def test_conference_endpoints_need_permission(client, fake_clock):
    make_user(client.engine, "plain", role="operator")
    login(client, "plain")
    assert client.get("/api/conference-groups").status_code in (401, 403)
    assert client.post("/api/conference-rooms/1/end").status_code in (401, 403)


def test_joined_conference_participant_counts_as_answered(admin, ami):
    mk_ext(admin, "1001")
    mk_room(admin)
    route(admin, "internal", ["1001", "1700", "u1"])
    with Session(admin.engine) as db:
        cdr_id = db.scalar(select(Cdr.id).where(Cdr.uniqueid == "u1"))
    # Asterisk для разговора в конференции присылает billsec = 0; «вошёл» = последний аргумент
    route(admin, "hangup", ["", "0", str(cdr_id), "0", "", "", "", "1"])
    with Session(admin.engine) as db:
        c = db.get(Cdr, cdr_id)
        assert c.disposition == "answered" and c.billsec >= 1 and c.answered_at is not None


def test_absent_invitees_and_call_again(admin, ami, fake_clock):
    a, b = mk_ext(admin, "1001"), mk_ext(admin, "1002")
    room = mk_room(admin)
    gid = admin.post("/api/conference-groups", json={"name": "Г", "member_ids": [a["id"], b["id"]]}).json()["id"]  # fmt: skip
    admin.post(f"/api/conference-rooms/{room['id']}/invite", json={"group_id": gid})
    ami.members = [member("1001")]  # 1001 вошёл, 1002 не взял трубку
    live = admin.get(f"/api/conference-rooms/{room['id']}/live").json()
    assert [p["number"] for p in live["participants"]] == ["1001"]
    assert [x["number"] for x in live["absent"]] == ["1002"]
    ami.calls.clear()
    fake_clock.advance(31)  # повторный набор разрешён после завершения предыдущего приглашения
    r = admin.post(f"/api/conference-rooms/{room['id']}/call", json={"number": "1002"})
    assert r.json() == {"called": 1, "already_in": 0, "failed": 0}
    assert [c["Channel"] for c in ami.calls] == ["PJSIP/1002"]
    assert admin.post(f"/api/conference-rooms/{room['id']}/call", json={"number": "1001"}).json()["called"] == 0  # fmt: skip
    assert admin.post(f"/api/conference-rooms/{room['id']}/call", json={"number": "999"}).status_code == 404  # fmt: skip


def test_unanswered_invitee_is_reported_quickly(admin, ami, fake_clock):
    from nodus import clock
    from nodus.models import PsContact

    a, b = mk_ext(admin, "1001"), mk_ext(admin, "1002")
    room = mk_room(admin)
    gid = admin.post("/api/conference-groups", json={"name": "Г", "member_ids": [a["id"], b["id"]]}).json()["id"]  # fmt: skip
    url = f"/api/conference-rooms/{room['id']}"
    with Session(admin.engine) as db:  # 1001 в сети, 1002 нет
        db.add(PsContact(id="1001;@x", uri="sip:1001@10.0.0.1", expiration_time=int(clock.utcnow().timestamp()) + 600, endpoint="1001"))  # fmt: skip
        db.commit()
    admin.post(url + "/invite", json={"group_id": gid})
    ami.members = []
    by = {x["number"]: x["status"] for x in admin.get(url + "/live").json()["absent"]}
    assert by == {"1001": "вызов идёт", "1002": "не в сети"}  # нет телефона — сразу ясно
    fake_clock.advance(25)  # звонок длится 20 с — прошло больше
    by = {x["number"]: x["status"] for x in admin.get(url + "/live").json()["absent"]}
    assert by["1001"] == "не ответил"
    with Session(admin.engine) as db:  # записи журнала закрыты, не «идут»
        assert all(c.disposition != "in_progress" for c in db.scalars(select(Cdr)))
