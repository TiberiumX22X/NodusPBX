import asyncio

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus import spy_service
from nodus.ami import Ami
from tests.helpers import login, login_admin, make_user
from tests.test_paging import FakeAmi, mk_ext, register


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    return client


@pytest.fixture()
def fake_ami(monkeypatch):
    """Поднимает поддельный AMI в отдельном потоке и подставляет его вместо настоящего."""
    import threading

    box: dict = {}
    ready = threading.Event()

    def serve():
        async def main():
            box["fake"] = FakeAmi({})
            box["port"] = await box["fake"].start()
            box["loop"] = asyncio.get_running_loop()
            ready.set()
            await asyncio.sleep(30)

        asyncio.run(main())

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    ready.wait(5)
    monkeypatch.setattr(spy_service, "ami_factory", lambda: Ami("127.0.0.1", box["port"], "s3cret"))
    return box["fake"]


def active_call(c, caller, callee):
    with Session(c.engine) as db:
        cdrs.start_call(db, uniqueid="u1", direction="internal", caller=caller, callee=callee,
                        trunk_id=None, suspicious=False, rejected_reason=None)  # fmt: skip
        db.commit()


def test_spy_modes_and_checks(admin, fake_ami):
    for n in ("1001", "1002", "1003"):
        mk_ext(admin, n)
    body = {"target": "1001", "supervisor": "1003", "mode": "listen"}
    r = admin.post("/api/monitor/spy", json=body)
    assert r.status_code == 409 and "не в сети" in r.json()["detail"]
    register(admin, "1003")
    r = admin.post("/api/monitor/spy", json=body)
    assert r.status_code == 409 and "нет разговора" in r.json()["detail"]
    active_call(admin, "1001", "1002")
    for mode, opts in (("listen", "qE"), ("whisper", "qwE"), ("barge", "qBE")):
        r = admin.post("/api/monitor/spy", json={**body, "mode": mode})
        assert r.status_code == 200, r.text
        call = fake_ami.calls[-1]
        assert call["Application"] == "ChanSpy" and call["Channel"] == "PJSIP/1003"
        assert call["Data"] == f"PJSIP/1001-,{opts}"
    assert admin.post("/api/monitor/spy", json={**body, "mode": "x"}).status_code == 422
    assert admin.post("/api/monitor/spy", json={**body, "supervisor": "1001"}).status_code == 422
    assert admin.post("/api/monitor/spy", json={**body, "target": "5555"}).status_code == 422
    with admin.engine.connect() as c:
        n = c.scalar(sa.text("select count(*) from audit_log where action='call_monitor_started'"))
    assert n == 3


def test_spy_requires_permission(client, fake_clock):
    make_user(client.engine, "ops", role="operator")
    login(client, "ops")
    r = client.post("/api/monitor/spy", json={"target": "1", "supervisor": "2"})
    assert r.status_code == 403
