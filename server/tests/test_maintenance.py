import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import maintenance_service as ms
from nodus.ami import AmiError
from nodus.models import AuditLog
from tests.helpers import login, login_admin, make_user

LOG = """\
[Oct  5 14:00:01] NOTICE[100] loader.c: Asterisk Ready.
[Oct  5 14:00:02] ERROR[101] res_odbc.c: ODBC сломался
[Oct  5 14:00:03] WARNING[102] chan_pjsip.c: предупреждение 1001
[Oct  5 14:00:04] VERBOSE[103] pbx.c: Executing something
"""
SIP = """\
[Oct  5 14:10:00] VERBOSE[200] res_pjsip_logger.c: <--- Received SIP request (353 bytes) from UDP:10.0.0.5:5060 --->
INVITE sip:1002@10.0.0.1 SIP/2.0
Call-ID: abc-111
From: <sip:1001@x>

[Oct  5 14:10:00] VERBOSE[201][C-00000001] pbx.c: Executing [s@nodus-run:1] Set(...)
[Oct  5 14:10:01] VERBOSE[202] res_pjsip_logger.c: <--- Transmitting SIP response (400 bytes) to UDP:10.0.0.5:5060 --->
SIP/2.0 180 Ringing
Call-ID: abc-111
CSeq: 1 INVITE

[Oct  5 14:10:02] VERBOSE[203] res_pjsip_logger.c: <--- Received SIP request (300 bytes) from UDP:10.0.0.9:5060 --->
OPTIONS sip:x SIP/2.0
Call-ID: zzz-222
"""


class FakeAmi:
    def __init__(self):
        self.commands: list[str] = []
        self.down = False

    async def connect(self):
        if self.down:
            raise AmiError("Нет связи с Asterisk")

    async def close(self):
        pass

    async def action(self, name, **f):
        self.commands.append(f["Command"])
        return {"Response": "Success"}


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


@pytest.fixture()
def env(admin, tmp_path, monkeypatch):
    log = tmp_path / "full"
    log.write_text(LOG)
    assert (
        admin.put("/api/settings/maintenance.asterisk_log", json={"value": str(log)}).status_code
        == 200
    )
    ami = FakeAmi()
    monkeypatch.setattr(ms, "ami_factory", lambda: ami)
    admin.log, admin.ami = log, ami
    return admin


def test_log_filters(env):
    r = env.get("/api/maintenance/log", params={"lines": 100}).json()
    assert len(r["lines"]) == 4
    r = env.get("/api/maintenance/log", params={"level": "ERROR"}).json()
    assert r["lines"] == [LOG.splitlines()[1]]
    r = env.get("/api/maintenance/log", params={"contains": "1001"}).json()
    assert len(r["lines"]) == 1 and "предупреждение" in r["lines"][0]
    assert len(env.get("/api/maintenance/log", params={"lines": 2}).json()["lines"]) == 2
    assert env.get("/api/maintenance/log", params={"level": "ЧТО"}).status_code == 422
    assert env.get("/api/maintenance/log", params={"source": "x"}).status_code == 422


def test_log_missing_file_is_reported(env):
    env.log.unlink()
    r = env.get("/api/maintenance/log")
    assert r.status_code == 404 and "недоступен" in r.json()["detail"]


def test_trace_start_view_stop_and_download(env):
    r = env.post("/api/maintenance/trace/start", json={"minutes": 5})
    assert r.status_code == 200 and r.json()["on"] is True and r.json()["seconds_left"] > 0
    assert env.ami.commands == ["pjsip set logger on"]
    with env.log.open("a") as f:  # Asterisk дописывает сообщения после включения
        f.write(SIP)
    t = env.get("/api/maintenance/trace").json()
    msgs = t["messages"]
    assert [m["direction"] for m in msgs] == ["in", "out", "in"]
    assert (
        msgs[0]["summary"] == "INVITE sip:1002@10.0.0.1 SIP/2.0" and msgs[0]["call_id"] == "abc-111"
    )
    assert msgs[1]["kind"] == "response" and msgs[1]["peer"] == "UDP:10.0.0.5:5060"
    assert "Executing" not in msgs[0]["text"]  # строки журнала между сообщениями не попадают
    flt = env.get("/api/maintenance/trace", params={"contains": "abc-111"}).json()["messages"]
    assert len(flt) == 2
    stop = env.post("/api/maintenance/trace/stop").json()
    assert stop["on"] is False and env.ami.commands[-1] == "pjsip set logger off"
    with env.log.open("a") as f:  # после остановки новое в трассу не попадает
        f.write(SIP)
    assert len(env.get("/api/maintenance/trace").json()["messages"]) == 3
    d = env.get("/api/maintenance/trace/download")
    assert d.status_code == 200 and "attachment" in d.headers["content-disposition"]
    assert "INVITE sip:1002@10.0.0.1" in d.text and "---> response" in d.text
    with Session(env.engine) as db:
        acts = [a.action for a in db.scalars(select(AuditLog))]
    assert {"sip_trace_started", "sip_trace_stopped", "sip_trace_downloaded"} <= set(acts)


def test_trace_host_filter_and_validation(env):
    assert env.post("/api/maintenance/trace/start", json={"minutes": 0}).status_code == 422
    assert env.post("/api/maintenance/trace/start", json={"minutes": 999}).status_code == 422
    bad = env.post("/api/maintenance/trace/start", json={"minutes": 5, "host": "10.0.0.5; rm -rf"})
    assert bad.status_code == 422 and env.ami.commands == []  # в команду Asterisk не попадает
    ok = env.post("/api/maintenance/trace/start", json={"minutes": 5, "host": "192.168.1.50"})
    assert ok.status_code == 200 and env.ami.commands == ["pjsip set logger host 192.168.1.50"]


def test_trace_expires_by_itself(env):
    env.post("/api/maintenance/trace/start", json={"minutes": 1})
    with Session(env.engine) as db:
        assert ms.check_expiry(db) is False  # время ещё не вышло
        db.commit()
    with Session(env.engine) as db:
        st = ms._state_row(db)
        st.value = {**st.value, "until": "2000-01-01T00:00:00+00:00"}
        db.commit()
    with Session(env.engine) as db:
        assert ms.check_expiry(db) is True
        db.commit()
    assert env.ami.commands[-1] == "pjsip set logger off"
    assert env.get("/api/maintenance/trace").json()["state"]["on"] is False


def test_trace_asterisk_down(env):
    env.ami.down = True
    r = env.post("/api/maintenance/trace/start", json={"minutes": 5})
    assert r.status_code == 503 and "Asterisk" in r.json()["detail"]
    assert env.get("/api/maintenance/trace").json()["state"]["on"] is False  # не включилась


def test_internal_state_setting_cannot_be_edited(env):
    r = env.put("/api/settings/maintenance.sip_trace", json={"value": {"on": True}})
    assert r.status_code == 422
    assert (
        env.put(
            "/api/settings/maintenance.asterisk_log", json={"value": "../etc/passwd"}
        ).status_code
        == 422
    )


def test_maintenance_needs_permission(client, fake_clock):
    make_user(client.engine, "plain", role="operator")
    login(client, "plain")
    assert client.get("/api/maintenance/log").status_code in (401, 403)
    assert client.post("/api/maintenance/trace/start", json={"minutes": 1}).status_code in (
        401,
        403,
    )


def test_journal_level_filter_for_service_logs():
    text = "\n".join(
        [
            "2026-10-11 10:00:00,1 INFO nodus.transcribe запись 1: готово",
            "2026-10-11 10:00:05,1 WARNING nodus.transcribe Расшифровка записи 2 не удалась: x",
            "2026-10-11 10:00:09,1 ERROR nodus.agi Ошибка цикла копий",
            "Traceback (most recent call last):",
        ]
    )
    errors = ms.filter_lines(text, lines=50, journal_level="ERROR")
    assert len(errors) == 2 and all("WARNING" not in x for x in errors)
    assert len(ms.filter_lines(text, lines=50, journal_level="WARNING")) == 3
    assert len(ms.filter_lines(text, lines=50, contains="transcribe")) == 2
    assert "agi" in ms.JOURNAL_UNITS
