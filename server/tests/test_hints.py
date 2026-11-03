import asyncio

import pytest
from sqlalchemy.orm import Session

from nodus import hints_service as hs
from tests.helpers import login_admin, make_user
from tests.test_asterisk_sync import mk_ext


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


class FakeAmi:
    def __init__(self):
        self.cmds = []

    async def command(self, cmd):
        self.cmds.append(cmd)
        return ""


def test_hint_per_active_extension(admin):
    mk_ext(admin, "1001")
    mk_ext(admin, "1002", "Петров")
    gone = mk_ext(admin, "1003", "Сидоров")
    assert admin.delete(f"/api/extensions/{gone['id']}").status_code in (200, 204)
    with Session(admin.engine) as db:
        text = hs.render(db)
    assert "exten => 1001,hint,PJSIP/1001\n" in text and "1002,hint,PJSIP/1002" in text
    assert "1003" not in text


def test_reload_only_when_changed(admin):
    mk_ext(admin, "1001")
    ami = FakeAmi()
    hs.forget()
    asyncio.run(hs.apply_hints(admin.engine, ami))
    asyncio.run(hs.apply_hints(admin.engine, ami))
    assert ami.cmds == ["dialplan reload"]
    mk_ext(admin, "1002", "Петров")
    asyncio.run(hs.apply_hints(admin.engine, ami))
    assert ami.cmds == ["dialplan reload"] * 2
    assert "1002,hint" in open(hs.hints_path(), encoding="utf-8").read()


def test_template_includes_hints_file():
    from pathlib import Path

    tpl = Path(__file__).parents[2] / "deploy/asterisk/extensions.conf.tpl"
    assert "#include nodus_hints.conf" in tpl.read_text(encoding="utf-8")
