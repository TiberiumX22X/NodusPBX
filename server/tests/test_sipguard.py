# ruff: noqa: F811
from sqlalchemy.orm import Session

from nodus import clock
from nodus import sipguard_service as sg
from nodus.models import SipBan
from tests.helpers import login, make_user
from tests.test_media import admin  # noqa: F401


def fail(ip, acct="7000", ev="ChallengeResponseFailed"):
    return {"Event": ev, "RemoteAddress": f"IPV4/UDP/{ip}/5060", "AccountID": acct}


def test_parse_remote():
    assert sg.parse_remote("IPV4/UDP/1.2.3.4/5060") == "1.2.3.4"
    assert sg.parse_remote("1.2.3.4") == "1.2.3.4"
    assert sg.parse_remote("мусор") is None


def test_counter_window():
    c = sg.Counter()
    assert c.add("1.1.1.1", 10, now=0) == 1
    assert c.add("1.1.1.1", 10, now=5) == 2
    assert c.add("1.1.1.1", 10, now=20) == 1


def test_block_after_threshold(admin, tmp_path):
    admin.put("/api/settings/sipguard.max_failures", json={"value": 3})
    path = tmp_path / "bans.conf"
    cnt = sg.Counter()
    with Session(admin.engine) as db:
        assert sg.on_failure(db, cnt, fail("203.0.113.9")) is None
        assert sg.on_failure(db, cnt, fail("203.0.113.9", ev="InvalidPassword")) is None
        row = sg.on_failure(db, cnt, fail("203.0.113.9"))
        assert row is not None and row.source == "auto" and row.failures == 3
        assert sg.write_acl(db, str(path)) is True
        assert sg.write_acl(db, str(path)) is False
        assert "deny=203.0.113.9/32" in path.read_text()
        db.commit()
    r = admin.get("/api/sipguard/bans").json()
    assert [b["ip"] for b in r] == ["203.0.113.9"]


def test_protected_and_off_and_watch(admin):
    admin.put("/api/settings/sipguard.max_failures", json={"value": 1})
    cnt = sg.Counter()
    with Session(admin.engine) as db:
        assert sg.on_failure(db, cnt, fail("127.0.0.1")) is None
        admin.put("/api/settings/sipguard.whitelist", json={"value": ["198.51.100.0/24"]})
    with Session(admin.engine) as db:
        assert sg.on_failure(db, cnt, fail("198.51.100.7")) is None
    admin.put("/api/settings/sipguard.mode", json={"value": "off"})
    with Session(admin.engine) as db:
        assert sg.on_failure(db, cnt, fail("203.0.113.1")) is None
    admin.put("/api/settings/sipguard.mode", json={"value": "watch"})
    with Session(admin.engine) as db:
        assert sg.on_failure(db, cnt, fail("203.0.113.1")) is None
        db.commit()
    assert admin.get("/api/sipguard/bans").json() == []


def test_manual_ban_unban_expire(admin):
    r = admin.post("/api/sipguard/bans", json={"ip": "203.0.113.50", "minutes": 30})
    assert r.status_code == 201
    assert admin.post("/api/sipguard/bans", json={"ip": "203.0.113.50"}).status_code == 409
    assert admin.post("/api/sipguard/bans", json={"ip": "127.0.0.1"}).status_code == 409
    assert admin.post("/api/sipguard/bans", json={"ip": "abc"}).status_code == 422
    bid = r.json()["id"]
    assert admin.delete(f"/api/sipguard/bans/{bid}").status_code == 200
    assert admin.delete(f"/api/sipguard/bans/{bid}").status_code == 404
    with Session(admin.engine) as db:
        row = sg.ban(db, "203.0.113.60", source="manual", reason="т", minutes=1)
        row.until = clock.utcnow().replace(year=2000)
        db.commit()
        assert sg.active_bans(db) == []
        assert sg.expire(db) == 1
        db.commit()
        assert db.query(SipBan).count() == 0


def test_permissions(admin):
    assert admin.put("/api/settings/sipguard.mode", json={"value": "bad"}).status_code == 422
    assert (
        admin.put("/api/settings/sipguard.whitelist", json={"value": ["не-сеть"]}).status_code
        == 422
    )
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "oper").status_code == 200
    assert admin.post("/api/sipguard/bans", json={"ip": "203.0.113.5"}).status_code == 403
    assert admin.delete("/api/sipguard/bans/1").status_code == 403


def test_write_acl_rewrites_in_place_without_temp_file(admin, tmp_path):
    path = tmp_path / "bans.conf"
    path.write_text("old\n")
    inode = path.stat().st_ino
    with Session(admin.engine) as db:
        assert sg.write_acl(db, str(path)) is True
    assert path.stat().st_ino == inode and not (tmp_path / "bans.conf.tmp").exists()


def test_security_event_with_response_header_reaches_handler():
    from nodus.ami import Ami

    got = []
    ami = Ami("127.0.0.1", 1, "x")
    ami.on_event = got.append
    ami._dispatch({"Event": "ChallengeResponseFailed", "Response": "abcdef", "RemoteAddress": "x"})
    ami._dispatch({"Event": "InvalidPassword", "Response": "abcdef"})
    assert [m["Event"] for m in got] == ["ChallengeResponseFailed", "InvalidPassword"]


def test_apply_acl_reloads_pjsip_only_when_file_changed(admin, tmp_path, monkeypatch):
    import asyncio

    path = tmp_path / "bans.conf"
    monkeypatch.setenv("NODUS_ACL_FILE", str(path))
    sg._applied.clear()
    cmds = []

    class FakeAmi:
        async def command(self, c):
            cmds.append(c)
            return ""

    async def run():
        await sg.apply_acl(admin.engine, FakeAmi())
        await sg.apply_acl(admin.engine, FakeAmi())  # без изменений — без перезагрузки
        with Session(admin.engine) as db:
            sg.ban(db, "203.0.113.70", source="manual", reason="т", minutes=5)
            db.commit()
            sg.write_acl(db)  # так делает портал: файл уже записан
        await sg.apply_acl(admin.engine, FakeAmi())

    asyncio.run(run())
    assert cmds == ["module reload res_pjsip.so"] * 2
    assert "203.0.113.70" in path.read_text()


def test_local_device_failures_make_event_without_ban(admin):
    from nodus.models import Event

    admin.put("/api/settings/sipguard.max_failures", json={"value": 3})
    admin.put("/api/settings/network.local_nets", json={"value": ["192.168.0.0/21"]})
    cnt = sg.Counter()
    with Session(admin.engine) as db:
        for _ in range(7):
            assert sg.on_failure(db, cnt, fail("192.168.0.34", "7002", "InvalidAccountID")) is None
        sg.on_failure(db, cnt, fail("127.0.0.1"))
        db.commit()
    with Session(admin.engine) as db:
        evs = db.query(Event).filter(Event.code == "sip_local_failures").all()
        assert len(evs) == 1 and evs[0].dedupe_key == "192.168.0.34" and evs[0].count == 2
        assert "7002" in evs[0].title and "такого номера нет" in evs[0].title
    assert admin.get("/api/sipguard/bans").json() == []


def test_whitelisted_address_is_silent(admin):
    from nodus.models import Event

    admin.put("/api/settings/sipguard.max_failures", json={"value": 1})
    admin.put("/api/settings/sipguard.whitelist", json={"value": ["198.51.100.0/24"]})
    cnt = sg.Counter()
    with Session(admin.engine) as db:
        sg.on_failure(db, cnt, fail("198.51.100.7"))
        db.commit()
        assert db.query(Event).filter(Event.code == "sip_local_failures").count() == 0
