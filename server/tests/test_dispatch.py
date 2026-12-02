import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus import dispatch_service
from nodus.models import DirectoryEntry, Extension, RingGroup
from tests.helpers import login, login_admin, make_user
from tests.test_paging import mk_ext, register


class FakeAmi:
    def __init__(self, channels=()):
        self.channels, self.actions, self.calls = list(channels), [], []

    async def connect(self):
        pass

    async def close(self):
        pass

    async def action_list(self, name, **f):
        return self.channels

    async def action(self, name, **f):
        self.actions.append((name, f))
        return {"Response": "Success"}

    async def originate_queued(self, **f):
        self.calls.append(f)
        return True


@pytest.fixture()
def admin(client, fake_clock, monkeypatch):
    monkeypatch.setattr("nodus.dispatch_live.snapshot", lambda _: None)
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    return client


@pytest.fixture()
def fake(monkeypatch):
    f = FakeAmi([{"Channel": "PJSIP/1001-0000002a", "BridgeId": "b1"},
                 {"Channel": "PJSIP/1002-0000002b", "BridgeId": "b1"}])  # fmt: skip
    monkeypatch.setattr(dispatch_service, "ami_factory", lambda: f)
    return f


def call(c, caller, callee, uid="u1", answer=False):
    with Session(c.engine) as db:
        cdrs.start_call(db, uniqueid=uid, direction="internal", caller=caller, callee=callee,
                        trunk_id=None, suspicious=False, rejected_reason=None)  # fmt: skip
        if answer:
            db.execute(
                sa.text("update cdr set answered_at = now() where uniqueid = :u"), {"u": uid}
            )
        db.commit()


def test_board_states_and_my_calls(admin):
    for n in ("1001", "1002", "1003", "1004"):
        mk_ext(admin, n)
    register(admin, "1001", "1002", "1003")
    call(admin, "1001", "1002", "u1", answer=True)
    call(admin, "1004", "1003", "u2")
    st = {r["number"]: r for r in admin.get("/api/dispatch/state?ext=1002").json()["board"]}
    assert st["1001"]["state"] == "talking" and st["1001"]["peer"] == "1002"
    assert st["1003"]["state"] == "ringing" and st["1003"]["peer"] == "1004"
    assert st["1004"]["state"] == "offline"
    body = admin.get("/api/dispatch/state?ext=1002").json()
    assert len(body["calls"]) == 1
    c = body["calls"][0]
    assert c["peer"] == "1001" and c["incoming"] is True and c["ringing"] is False
    assert admin.get("/api/dispatch/state").json()["calls"] == []


def test_directory_search(admin):
    mk_ext(admin, "1001")
    with Session(admin.engine) as db:
        ext = db.scalar(sa.select(Extension).where(Extension.number == "1001"))
        db.add(
            DirectoryEntry(
                full_name="Иванов Пётр",
                position="Бухгалтер",
                department="Финансы",
                extension_id=ext.id,
                mobile="+7 900 111-22-33",
            )
        )
        db.add(
            RingGroup(
                number="2000",
                name="Бухгалтерия",
                strategy="ringall",
                timeout_seconds=20,
                fallback_type="none",
            )
        )
        db.commit()
    r = admin.get("/api/dispatch/directory", params={"q": "бухг"}).json()
    kinds = {(x["kind"], x["number"]) for x in r}
    assert ("person", "1001") in kinds and ("mobile", "+79001112233") in kinds
    assert ("ring_group", "2000") in kinds
    assert [x["number"] for x in admin.get("/api/dispatch/directory?q=1001").json()][0] == "1001"
    assert admin.get("/api/dispatch/directory?q=иванов+фин").json()
    assert admin.get("/api/dispatch/directory?q=").json() == []
    assert admin.get("/api/dispatch/directory?q=ъъъ").json() == []


def test_transfer(admin, fake):
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    r = admin.post("/api/dispatch/transfer", json={"ext": "1001", "target": "1002"})
    assert r.status_code == 200, r.text
    name, f = fake.actions[-1]
    assert name == "BlindTransfer" and f["Channel"] == "PJSIP/1001-0000002a"
    assert f["Exten"] == "1002" and f["Context"] == "from-internal"
    assert (
        admin.post("/api/dispatch/transfer", json={"ext": "1001", "target": "1001"}).status_code
        == 422
    )
    assert (
        admin.post("/api/dispatch/transfer", json={"ext": "1001", "target": "ab"}).status_code
        == 422
    )
    assert (
        admin.post("/api/dispatch/transfer", json={"ext": "9999", "target": "1002"}).status_code
        == 422
    )
    fake.channels.clear()
    r = admin.post("/api/dispatch/transfer", json={"ext": "1001", "target": "1002"})
    assert r.status_code == 409 and "нет разговора" in r.json()["detail"]
    with admin.engine.connect() as c:
        n = c.scalar(sa.text("select count(*) from audit_log where action='dispatch_transfer'"))
    assert n == 1


def test_pickup(admin, fake, monkeypatch):
    monkeypatch.setattr("nodus.dispatch_live.snapshot", lambda _: [])
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    body = {"ext": "1001", "target": "1002"}
    assert admin.post("/api/dispatch/pickup", json=body).status_code == 409  # ничего не звонит
    register(admin, "1001", "1002")
    call(admin, "1003", "1002")
    monkeypatch.setattr("nodus.dispatch_live.snapshot", lambda _: [
        {"Channel": "PJSIP/1002-0000002b", "ChannelStateDesc": "Ringing",
         "ConnectedLineNum": "1003", "BridgeId": ""},
    ])
    r = admin.post("/api/dispatch/pickup", json=body)
    assert r.status_code == 200, r.text
    c = fake.calls[-1]
    assert c["Application"] == "PickupChan" and c["Channel"] == "PJSIP/1001"
    assert c["Data"] == "PJSIP/1002-,p"


def test_dispatcher_role_and_permission(client, fake_clock):
    make_user(client.engine, "ops", role="operator")
    login(client, "ops")
    assert client.get("/api/dispatch/state").status_code == 403
    assert (
        client.post("/api/dispatch/transfer", json={"ext": "1", "target": "2"}).status_code == 403
    )
    with client.engine.connect() as c:
        n = c.scalar(
            sa.text(
                "select count(*) from role_permissions rp join roles r on r.id = rp.role_id "
                "join permissions p on p.id = rp.permission_id "
                "where r.name = 'dispatcher' and p.code = 'dispatcher.use'"
            )
        )
    assert n == 1


def test_favorites_are_personal(admin, client, fake_clock):
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    assert admin.get("/api/dispatch/favorites").json() == []
    assert admin.put("/api/dispatch/favorites/1002").status_code == 200
    assert admin.put("/api/dispatch/favorites/1002").status_code == 200  # повтор не плодит строк
    assert admin.put("/api/dispatch/favorites/1001").status_code == 200
    assert admin.put("/api/dispatch/favorites/9999").status_code == 404
    assert admin.get("/api/dispatch/favorites").json() == ["1001", "1002"]
    admin.post("/api/auth/logout")

    make_user(client.engine, "disp", role="dispatcher", must_change_password=False)
    assert login(client, "disp").json()["status"] == "ok"
    assert client.get("/api/dispatch/favorites").json() == []  # у другого пользователя свои
    assert client.put("/api/dispatch/favorites/1001").status_code == 200
    assert client.delete("/api/dispatch/favorites/1001").status_code == 200
    assert client.get("/api/dispatch/favorites").json() == []


def test_favorites_need_permission(client):
    assert client.get("/api/dispatch/favorites").status_code == 401
