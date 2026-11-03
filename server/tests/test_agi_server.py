import asyncio

import pytest

from nodus import agi_server as agi
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def test_plan_vars_for_dial_and_reject():
    v = agi.plan_vars(
        {
            "action": "dial",
            "steps": [{"targets": ["PJSIP/1", "PJSIP/2"], "timeout": 15}],
            "mark": True,
            "group_id": 7,
        }  # fmt: skip
    )
    assert v["NODUS_T1"] == "PJSIP/1&PJSIP/2" and v["NODUS_TO1"] == "15"
    assert v["NODUS_STEPS"] == "1" and v["NODUS_MARK"] == "1" and v["NODUS_GROUP"] == "7"
    r = agi.plan_vars({"action": "reject", "reason": "Номер не назначен"})
    assert r["NODUS_CAUSE"] == "1"
    assert (
        agi.plan_vars({"action": "reject", "reason": "Антифрод: вызов отклонён"})["NODUS_CAUSE"]
        == "21"
    )


def test_fastagi_over_socket(admin):
    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    for n in ("1001", "1002"):
        assert admin.post("/api/extensions", json={"number": n, "name": n}).status_code == 201

    async def scenario():
        server = await asyncio.start_server(agi.make_handler(admin.engine), "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        async with server:
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(
                b"agi_network: yes\nagi_network_script: internal\nagi_arg_1: 1001\n"
                b"agi_arg_2: 1002\n\n"
            )
            await w.drain()
            got = {}
            while line := await r.readline():
                text = line.decode().strip()
                assert text.startswith("SET VARIABLE ")
                _, _, name, value = text.split(" ", 3)
                got[name] = value.strip('"')
                w.write(b"200 result=1\n")
                await w.drain()
            w.close()
            return got

    got = asyncio.run(scenario())
    assert got["NODUS_ACTION"] == "dial" and got["NODUS_T1"] == "PJSIP/1002"


def test_selftest_route_answers_ok_and_touches_no_calls(admin):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from nodus.models import Cdr

    with Session(admin.engine) as db:
        assert agi.handle_route(db, "selftest", []) == {"NODUS_SELFTEST": "ok"}
        assert db.scalar(select(func.count()).select_from(Cdr)) == 0
