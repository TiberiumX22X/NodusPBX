# ruff: noqa: S603, S607, S324
"""Живая проверка на настоящем Asterisk (make asterisk-test; нужны asterisk, unixODBC, PostgreSQL).

Поднимает отдельный Asterisk с конфигурацией из deploy/asterisk-setup.sh на нестандартных
портах, службу AGI NodusPBX и тестовые SIP-клиенты: регистрация, внутренний звонок, группа,
исходящий и входящий через «транк», антифрод.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
import sqlalchemy as sa

from nodus import dbsetup
from tests.helpers import login_admin, make_user
from tests.sipua import Ua

pytestmark = pytest.mark.skipif(
    not (os.environ.get("NODUS_LIVE") and shutil.which("asterisk")),
    reason="живой Asterisk: NODUS_LIVE=1 и asterisk в PATH",
)
ROOT = Path(__file__).resolve().parents[2]
SIP, AGI = 5070, 4579
PBX = ("127.0.0.1", SIP)
TRUNK_IP = "127.0.0.2"


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


@pytest.fixture()
def pbx(admin, tmp_path):
    url = admin.engine.url
    ast_pw = "ast-live-pass"
    with admin.engine.begin() as c:
        c.execute(sa.text(f"ALTER ROLE asterisk_rt PASSWORD '{ast_pw}'"))
    admin.put("/api/settings/recordings.dir", json={"value": str(tmp_path / "rec")})
    admin.put("/api/settings/ivr.sounds_dir", json={"value": str(tmp_path / "sounds")})
    dbsetup.apply_grants(url.render_as_string(hide_password=False))
    env = tmp_path / "nodus.env"
    env.write_text(
        f"NODUS_DATABASE_URL={url.render_as_string(hide_password=False)}\n"
        f"NODUS_ASTERISK_DB_PASSWORD={ast_pw}\n"
        "NODUS_AMI_PORT=5039\n"
    )
    etc = tmp_path / "etc"
    odbc = tmp_path / "odbc.ini"
    subprocess.run(
        ["bash", str(ROOT / "deploy/asterisk-setup.sh"), "--etc", str(etc), "--env", str(env),
         "--sip-port", str(SIP), "--agi-port", str(AGI), "--odbc-ini", str(odbc)],
        check=True,
    )  # fmt: skip
    for f in Path("/etc/asterisk").glob("*.conf"):  # остальные файлы — из стандартного набора
        if not (etc / f.name).exists():
            shutil.copy(f, etc / f.name)
    for d in ("var", "spool", "run", "log"):
        (tmp_path / d).mkdir()
    (etc / "asterisk.conf").write_text(
        f"[directories]\nastetcdir => {etc}\nastmoddir => /usr/lib/asterisk/modules\n"
        f"astvarlibdir => /var/lib/asterisk\nastdbdir => {tmp_path}/var\n"
        f"astkeydir => /var/lib/asterisk\nastdatadir => /var/lib/asterisk\n"
        f"astagidir => /var/lib/asterisk/agi-bin\nastspooldir => {tmp_path}/spool\n"
        f"astrundir => {tmp_path}/run\nastlogdir => {tmp_path}/log\n"
        f"[options]\nverbose = 3\n"
    )
    (etc / "logger.conf").write_text("[logfiles]\nfull => notice,warning,error,verbose\n")
    (etc / "rtp.conf").write_text("[general]\nrtpstart=31000\nrtpend=31100\n")
    (etc / "cdr.conf").write_text("[general]\nenable=yes\n")
    ami_env = dict(
        line.split("=", 1) for line in env.read_text().splitlines() if line.startswith("NODUS_AMI")
    )
    assert ami_env.get("NODUS_AMI_SECRET"), "asterisk-setup.sh должен создать секрет AMI"
    os.environ.update(ami_env)  # веб-часть тоже ходит в AMI (прослушивание)
    senv = {
        **os.environ,
        **ami_env,
        "ODBCINI": str(odbc),
        "NODUS_DATABASE_URL": url.render_as_string(hide_password=False),
    }
    agi = subprocess.Popen(
        [sys.executable, "-m", "nodus.cli", "agi-server", "--port", str(AGI)],
        env=senv, cwd=ROOT / "server", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )  # fmt: skip
    import socket

    for _ in range(40):
        if agi.poll() is not None:
            pytest.fail("служба AGI упала: " + agi.stdout.read().decode(errors="replace")[-2000:])
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", AGI)) == 0:
                break
        time.sleep(0.25)
    else:
        pytest.fail("служба AGI не слушает порт")
    ast = subprocess.Popen(
        ["asterisk", "-C", str(etc / "asterisk.conf"), "-f", "-U", "root"],
        env=senv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip

    def cli(cmd):
        return subprocess.run(
            ["asterisk", "-C", str(etc / "asterisk.conf"), "-rx", cmd],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=senv, timeout=30,
        ).stdout + ""  # fmt: skip

    for _ in range(60):
        if "fully booted" in cli("core waitfullybooted").lower():
            break
        time.sleep(0.5)
    else:
        pytest.fail("Asterisk не стартовал: " + (tmp_path / "log/full").read_text()[-2000:])
    admin.cli = cli
    admin.recdir = tmp_path / "rec"
    admin.agi = agi
    admin.logfile = tmp_path / "log/full"
    uas = []

    def mk_ua(*a, **k):
        u = Ua(*a, **k)
        uas.append(u)
        return u

    admin.mk_ua = mk_ua
    try:
        yield admin
    finally:
        for u in uas:
            u.close()
        ast.terminate()
        agi.terminate()
        for k in ami_env:
            os.environ.pop(k, None)

        ast.wait(10)
        agi.wait(10)


def mk_ext(c, number, name):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def ring_and_answer(callee, caller_ua, number):
    """Звонит и отвечает на стороне callee; возвращает код ответа вызывающему и Call."""
    import threading

    res = {}

    def run():
        inv = callee.wait_invite(10)
        res["inv"] = inv
        if inv:
            callee.answer(inv)

    t = threading.Thread(target=run)
    t.start()
    code, call = caller_ua.call(number)
    t.join()
    return code, call, res.get("inv")


def test_registration_and_internal_call(pbx):
    a, b = mk_ext(pbx, "1001", "А"), mk_ext(pbx, "1002", "Б")
    ua, ub = pbx.mk_ua("1001", a["sip_password"], PBX), pbx.mk_ua("1002", b["sip_password"], PBX)
    assert ua.register() == 200
    assert ub.register() == 200
    bad = pbx.mk_ua("1001", "неверный", PBX)
    assert bad.register() in (401, 403)
    with pbx.engine.connect() as c:
        print("CONTACTS", c.execute(sa.text("select id, uri, endpoint from ps_contacts")).all())
    print(pbx.cli("pjsip show endpoints"), pbx.cli("pjsip show aors"))
    assert "1001" in pbx.cli("pjsip show contacts")
    reg = {e["number"]: e for e in pbx.get("/api/monitor").json()["extensions"]}
    assert reg["1001"]["state"] == "online" and reg["1001"]["registrations"] == 1
    code, call, inv = ring_and_answer(ub, ua, "1002")
    assert code == 200 and inv is not None, pbx.logfile.read_text()[-3000:]
    time.sleep(2)
    mon = pbx.get("/api/monitor").json()
    assert mon["summary"]["calls_now"] == 1 and mon["summary"]["online"] == 2, mon
    assert {e["number"]: e["state"] for e in mon["extensions"]} == {"1001": "busy", "1002": "busy"}
    assert call.bye() == 200
    assert ub.wait_bye()
    time.sleep(5)  # служба AGI заносит запись после закрытия файла
    items = pbx.get("/api/calls").json()["items"]
    first = items[0]
    assert first["disposition"] == "answered" and first["answered_by"] == "1002"
    assert (first["caller"], first["callee"], first["direction"]) == ("1001", "1002", "internal")
    assert first["billsec"] >= 1 and first["recording_id"]  # запись найдена и слушается из портала
    audio = pbx.get(f"/api/recordings/{first['recording_id']}/audio")
    assert audio.status_code == 200 and audio.content[:4] == b"RIFF"
    code, _ = ua.call("1555")  # номер не назначен
    assert code == 404, code


def test_ring_group_and_conference_dialled(pbx):
    es = [mk_ext(pbx, str(1001 + i), f"С{i}") for i in range(3)]
    ua = pbx.mk_ua("1001", es[0]["sip_password"], PBX)
    ub = pbx.mk_ua("1002", es[1]["sip_password"], PBX)
    uc = pbx.mk_ua("1003", es[2]["sip_password"], PBX)
    for u in (ua, ub, uc):
        assert u.register() == 200
    r = pbx.post("/api/ring-groups", json={"number": "1200", "name": "Г", "strategy": "ringall",
        "timeout_seconds": 10, "member_ids": [es[1]["id"], es[2]["id"]],
        "fallback_type": "none"})  # fmt: skip
    assert r.status_code == 201, r.text
    import threading

    got = {}

    def member(u, key, answer):
        inv = u.wait_invite(10)
        got[key] = inv is not None
        if inv and answer:
            u.answer(inv)
        elif inv:
            u.reply(inv, 486, "Busy Here")

    ts = [threading.Thread(target=member, args=(ub, "b", False)),
          threading.Thread(target=member, args=(uc, "c", True))]  # fmt: skip
    [t.start() for t in ts]
    code, call = ua.call("1200")
    [t.join() for t in ts]
    assert got == {"b": True, "c": True} and code == 200
    call.bye()
    uc.wait_bye()


def test_outbound_and_inbound_via_trunk_with_antifraud(pbx):
    a = mk_ext(pbx, "1001", "А")
    ua = pbx.mk_ua("1001", a["sip_password"], PBX)
    assert ua.register() == 200
    t = pbx.post("/api/trunks", json={"name": "Тест", "host": TRUNK_IP, "port": 5071}).json()
    sim = pbx.mk_ua("provider", "x", PBX, ip=TRUNK_IP)
    sim.sock.close()
    import socket

    sim.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sim.sock.bind((TRUNK_IP, 5071))
    sim.port = 5071
    pbx.post("/api/outbound-routes", json={"prefix": "8", "strip_digits": 1, "add_prefix": "7",
        "trunk_id": t["id"]})  # fmt: skip
    prof = pbx.post("/api/profiles", json={"name": "Все"}).json()
    pbx.post("/api/directions", json={"name": "Россия", "kind": "prefix", "prefixes": ["8"]})
    dirs = pbx.get("/api/directions").json()
    pbx.put(
        f"/api/extensions/{a['id']}", json={"number": "1001", "name": "А", "profile_id": prof["id"]}
    )
    pbx.put(
        f"/api/profiles/{prof['id']}/matrix", json={"cells": {str(d["id"]): True for d in dirs}}
    )
    # исходящий: провайдер получает номер в виде 79121234567
    code, call, inv = ring_and_answer(sim, ua, "89121234567")
    assert code == 200 and inv is not None, pbx.logfile.read_text()[-3000:]
    assert inv.first.startswith("INVITE sip:79121234567@"), inv.first
    call.bye()
    sim.wait_bye()
    # входящий на добавочный
    r = pbx.post("/api/inbound-routes", json={"pattern": "83476XXXXX", "trunk_id": t["id"],
        "dest_type": "extension", "extension_id": a["id"]})  # fmt: skip
    assert r.status_code == 201, r.text
    caller = sim  # тот же «провайдер» теперь звонит нам
    caller.user = caller.name = "89270000000"
    code, call, inv = ring_and_answer(ua, caller, "8347611111")
    assert code == 200 and inv is not None, pbx.logfile.read_text()[-3000:]
    call.bye()
    ua.wait_bye()
    # неизвестный номер: нет маршрута
    code, _ = caller.call("70000")
    assert code >= 400
    # антифрод в режиме блокировки: номер из чёрного списка отклоняется
    pbx.put("/api/settings", json={"values": {"antifraud.mode": "enforce"}})
    pbx.post("/api/number-lists", json={"list_kind": "black", "pattern": "89270000000"})
    code, _ = caller.call("8347611111")
    assert code == 403


def test_queue_and_ivr(pbx):
    pbx.put("/api/settings/asterisk.qualify_seconds", json={"value": 2})
    a, b = mk_ext(pbx, "1001", "А"), mk_ext(pbx, "1002", "Б")
    ua, ub = pbx.mk_ua("1001", a["sip_password"], PBX), pbx.mk_ua("1002", b["sip_password"], PBX)
    assert ua.register() == 200 and ub.register() == 200
    ub.recv_until(lambda m: False, 4)  # отвечаем на проверку доступности (OPTIONS)
    q = pbx.post("/api/queues", json={"number": "1400", "name": "Поддержка",
                 "members": [{"extension_id": b["id"]}], "announce_position": False}).json()  # fmt: skip
    assert "nodus-" in pbx.cli("queue show"), pbx.logfile.read_text()[-3000:]
    time.sleep(1)
    assert "Not in use" in pbx.cli("queue show"), pbx.cli("queue show")
    code, call, inv = ring_and_answer(ub, ua, "1400")
    assert code == 200 and inv is not None, pbx.logfile.read_text()[-3000:]
    time.sleep(1)
    assert call.bye() == 200
    time.sleep(3)
    row = pbx.get("/api/calls").json()["items"][0]
    assert row["callee"] == "1400" and row["disposition"] == "answered", row
    assert row["answered_by"] == "1002", (row, pbx.logfile.read_text()[-2500:])
    # меню без нажатия: ожидание, затем «если нет выбора» → добавочный 1002
    ivr = pbx.post("/api/ivr", json={"number": "1500", "name": "Меню", "wait_seconds": 2,
                   "retries": 0, "fail_type": "extension", "fail_id": b["id"]}).json()  # fmt: skip
    assert ivr["id"]
    code, call, inv = ring_and_answer(ub, ua, "1500")
    assert code == 200 and inv is not None, pbx.logfile.read_text()[-3000:]
    assert call.bye() == 200
    assert q["id"]


def test_paging_over_ami(pbx, tmp_path):
    import io
    import wave

    a, b = mk_ext(pbx, "1001", "А"), mk_ext(pbx, "1002", "Б")
    ua, ub = pbx.mk_ua("1001", a["sip_password"], PBX), pbx.mk_ua("1002", b["sip_password"], PBX)
    assert ua.register() == 200 and ub.register() == 200
    pbx.put("/api/settings/ivr.sounds_dir", json={"value": str(tmp_path / "sounds")})
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000)
    snd = pbx.post("/api/sounds", params={"name": "Тест"}, content=buf.getvalue()).json()
    job = pbx.post("/api/paging", json={"sound_id": snd["id"]}).json()
    assert job["total"] == 2, job
    import threading

    got = {}

    def answer(ua_, key):
        inv = ua_.wait_invite(15)
        got[key] = inv
        if inv:
            ua_.answer(inv)

    ts = [threading.Thread(target=answer, args=(u, k)) for u, k in ((ua, "a"), (ub, "b"))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert got["a"] and got["b"], pbx.logfile.read_text()[-3000:]
    for _ in range(40):
        j = pbx.get(f"/api/paging/jobs/{job['id']}").json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.5)
    assert j["status"] == "done" and j["answered"] == 2, (j, pbx.logfile.read_text()[-3000:])


def test_spy_over_ami(pbx):
    import threading

    es = [mk_ext(pbx, str(1001 + i), f"Т{i}") for i in range(3)]
    ua, ub, uc = (pbx.mk_ua(e["number"], e["sip_password"], PBX) for e in es)
    assert ua.register() == ub.register() == uc.register() == 200
    code, call, inv = ring_and_answer(ub, ua, "1002")
    assert code == 200 and inv is not None
    time.sleep(1)
    got = {}

    def sup():
        got["inv"] = uc.wait_invite(15)
        if got["inv"]:
            uc.answer(got["inv"])

    t = threading.Thread(target=sup)
    t.start()
    r = pbx.post(
        "/api/monitor/spy", json={"target": "1001", "supervisor": "1003", "mode": "listen"}
    )
    assert r.status_code == 200, r.text
    t.join()
    assert got["inv"], pbx.logfile.read_text()[-3000:]
    time.sleep(1.5)
    assert "ChanSpy" in pbx.cli("core show channels concise"), pbx.logfile.read_text()[-2500:]
    assert call.bye() == 200


def _wav(seconds=1.0):
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * seconds))
    return buf.getvalue()


def test_moh_and_system_messages(pbx, tmp_path):
    a = mk_ext(pbx, "1001", "А")
    ua = pbx.mk_ua("1001", a["sip_password"], PBX)
    assert ua.register() == 200
    song = pbx.post("/api/sounds", params={"name": "Музыка"}, content=_wav(2)).json()
    msg = pbx.post("/api/sounds", params={"name": "Нет такого"}, content=_wav()).json()
    r = pbx.put("/api/moh", json={"sound_ids": [song["id"]]}).json()
    assert r["reloaded"] is True and r["files"] == 1, r  # Asterisk принял Reload по AMI
    assert "default" in pbx.cli("moh show classes"), pbx.cli("moh show classes")
    pbx.put("/api/system-messages", json={"invalid_number": msg["id"]})
    code, _ = ua.call("1555")  # номер не назначен: сообщение, затем отбой 404
    assert code == 404, code
    time.sleep(1)
    log = pbx.logfile.read_text()
    assert f"{tmp_path}/sounds/{msg['id']}" in log and "Playing" in log, log[-3000:]


def test_conference_moderator_live_kick_invite_and_record(pbx):
    import threading

    es = [mk_ext(pbx, str(1001 + i), f"К{i}") for i in range(3)]
    uas = [pbx.mk_ua(e["number"], e["sip_password"], PBX) for e in es]
    for u in uas:
        assert u.register() == 200
    room = pbx.post("/api/conference-rooms", json={"number": "1700", "name": "Планёрка",
        "record": True, "moderator_ids": [es[0]["id"]]}).json()  # fmt: skip
    base = f"/api/conference-rooms/{room['id']}"
    assert pbx.get(base + "/live").json()["participants"] == []
    code_a, call_a = uas[0].call("1700")
    code_b, call_b = uas[1].call("1700")
    assert code_a == 200 and code_b == 200
    time.sleep(1.5)
    people = {p["number"]: p for p in pbx.get(base + "/live").json()["participants"]}
    assert set(people) == {"1001", "1002"}, people
    assert people["1001"]["moderator"] is True and people["1002"]["moderator"] is False
    assert (
        pbx.post(
            base + "/mute", json={"channel": people["1002"]["channel"], "muted": True}
        ).status_code
        == 200
    )
    time.sleep(0.5)
    now = {p["number"]: p for p in pbx.get(base + "/live").json()["participants"]}
    assert now["1002"]["muted"] is True and now["1001"]["muted"] is False
    # группа: третий добавочный получает звонок и попадает в комнату
    g = pbx.post("/api/conference-groups", json={"name": "Г", "member_ids": [es[2]["id"]]}).json()
    got = {}

    def callee():
        inv = uas[2].wait_invite(15)
        got["inv"] = inv is not None
        if inv:
            uas[2].answer(inv)

    t = threading.Thread(target=callee)
    t.start()
    r = pbx.post(base + "/invite", json={"group_id": g["id"]}).json()
    t.join()
    assert r["called"] == 1 and got["inv"] is True, r
    time.sleep(1.5)
    assert {p["number"] for p in pbx.get(base + "/live").json()["participants"]} == {
        "1001",
        "1002",
        "1003",
    }
    # отключение участника
    assert pbx.post(base + "/kick", json={"channel": people["1002"]["channel"]}).json() == {
        "kicked": 1
    }
    assert uas[1].wait_bye(8)
    time.sleep(1)
    assert {p["number"] for p in pbx.get(base + "/live").json()["participants"]} == {"1001", "1003"}
    assert pbx.post(base + "/end").json() == {"kicked": 2}
    assert uas[0].wait_bye(8)
    # запись конференции целиком появляется в журнале одним файлом
    rec_id = None
    for _ in range(60):
        rows = pbx.get("/api/calls").json()
        rows = rows["items"] if isinstance(rows, dict) else rows
        ids = {c["recording_id"] for c in rows if c["recording_id"]}
        if ids:
            rec_id = ids.pop()
            break
        time.sleep(1)
    assert rec_id, "запись конференции не попала в журнал"
    assert pbx.get(f"/api/recordings/{rec_id}/audio").status_code == 200
    _ = (call_a, call_b)


def test_sip_settings_applied_and_call_duration_limit(pbx):
    for k, v in (("sip.reg_min", 60), ("sip.reg_default", 300), ("sip.reg_max", 600),
                 ("sip.timers", "yes"), ("sip.dscp_audio", "ef"),
                 ("calls.max_duration_seconds", 4)):  # fmt: skip
        assert pbx.put("/api/settings", json={"values": {k: v}}).status_code == 200
    a, b = mk_ext(pbx, "1001", "А"), mk_ext(pbx, "1002", "Б")
    ua = pbx.mk_ua("1001", a["sip_password"], PBX)
    ub = pbx.mk_ua("1002", b["sip_password"], PBX)
    assert ua.register() == 200 and ub.register() == 200  # Asterisk принял новые поля PJSIP
    code, call, _inv = ring_and_answer(ub, ua, "1002")
    assert code == 200
    t0 = time.time()
    assert ub.wait_bye(12), "предел длительности не сработал"
    assert 2 <= time.time() - t0 <= 9
    _ = call


def test_maintenance_log_and_sip_trace(pbx):
    assert pbx.put("/api/settings/maintenance.asterisk_log",
                   json={"value": str(pbx.logfile)}).status_code == 200  # fmt: skip
    log = pbx.get("/api/maintenance/log", params={"lines": 50, "contains": "Asterisk"}).json()
    assert log["lines"], "журнал Asterisk пуст"
    a = mk_ext(pbx, "1001", "А")
    ua = pbx.mk_ua("1001", a["sip_password"], PBX)
    r = pbx.post("/api/maintenance/trace/start", json={"minutes": 5})
    assert r.status_code == 200, r.text  # AMI принял «pjsip set logger on»
    assert ua.register() == 200
    time.sleep(1)
    msgs = pbx.get("/api/maintenance/trace").json()["messages"]
    assert any(m["direction"] == "in" and m["summary"].startswith("REGISTER") for m in msgs), msgs
    assert any(m["kind"] == "response" and "200 OK" in m["summary"] for m in msgs)
    assert pbx.post("/api/maintenance/trace/stop").json()["on"] is False
    n = len(pbx.get("/api/maintenance/trace").json()["messages"])
    ua.register()
    time.sleep(1)
    assert len(pbx.get("/api/maintenance/trace").json()["messages"]) == n  # выключено: не растёт
