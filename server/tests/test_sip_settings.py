# ruff: noqa: S603, S607
import os
import subprocess
from pathlib import Path

from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus.models import PsAor, PsEndpoint
from tests.test_phones import admin, mk_ext, set_setting  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def put(c, values):
    return c.put("/api/settings", json={"values": values})


def test_sip_validation(admin):  # noqa: F811
    assert put(admin, {"sip.udp_port": 0}).status_code == 422
    assert put(admin, {"sip.udp_port": 70000}).status_code == 422
    assert put(admin, {"sip.tcp_port": 0}).status_code == 200  # TCP можно выключить
    assert put(admin, {"sip.timers": "иногда"}).status_code == 422
    assert put(admin, {"sip.dscp_audio": "ef"}).status_code == 200
    assert put(admin, {"sip.dscp_audio": "999"}).status_code == 422
    assert put(admin, {"sip.session_expires": 30}).status_code == 422
    assert put(admin, {"calls.max_duration_seconds": -1}).status_code == 422
    assert put(admin, {"calls.max_duration_seconds": 0}).status_code == 200


def test_sip_cross_checks(admin):  # noqa: F811
    r = put(admin, {"sip.reg_min": 500, "sip.reg_default": 300})
    assert r.status_code == 422 and "минимум" in r.json()["detail"]
    assert (
        put(admin, {"sip.reg_min": 120, "sip.reg_default": 600, "sip.reg_max": 900}).status_code
        == 200
    )
    assert put(admin, {"sip.reg_max": 100}).status_code == 422  # меньше срока по умолчанию
    assert put(admin, {"sip.session_expires": 200, "sip.session_min_se": 300}).status_code == 422
    r = put(admin, {"sip.tcp_port": 5061, "sip.tls_port": 5061})
    assert r.status_code == 422 and "TCP и TLS" in r.json()["detail"]


def test_registration_timers_and_dscp_reach_pjsip_tables(admin):  # noqa: F811
    mk_ext(admin)
    set_setting(admin, "sip.reg_min", 120)
    set_setting(admin, "sip.reg_default", 900)
    set_setting(admin, "sip.reg_max", 1800)
    set_setting(admin, "sip.timers", "forced")
    set_setting(admin, "sip.session_expires", 600)
    set_setting(admin, "sip.dscp_audio", "ef")
    with Session(admin.engine) as db:
        aor = db.get(PsAor, "1001")
        ep = db.get(PsEndpoint, "1001")
        assert (aor.minimum_expiration, aor.default_expiration, aor.maximum_expiration) == (
            120, 900, 1800)  # fmt: skip
        assert ep.timers == "forced" and ep.timers_sess_expires == 600 and ep.timers_min_se == 90
        assert ep.tos_audio == "ef"
    set_setting(admin, "sip.dscp_audio", "cs0")
    with Session(admin.engine) as db:
        assert db.get(PsEndpoint, "1001").tos_audio is None  # без метки: поле не задаётся


def test_max_duration_passed_to_dialplan(admin):  # noqa: F811
    mk_ext(admin, "1001")
    mk_ext(admin, "1002", "Второй")
    with Session(admin.engine) as db:
        assert agi.handle_route(db, "internal", ["1001", "1002", "u1"])["NODUS_MAXDUR"] == "10800"
    set_setting(admin, "calls.max_duration_seconds", 0)
    with Session(admin.engine) as db:
        assert agi.handle_route(db, "internal", ["1001", "1002", "u2"])["NODUS_MAXDUR"] == "0"


def _render(tmp_path, answers, extra=()):
    bindir = tmp_path / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    cases = "\n".join(f"  *\"{k}\"*) echo '{v}';;" for k, v in answers.items())
    (bindir / "psql").write_text(f'#!/bin/bash\ncase "$*" in\n{cases}\n  *) echo;;\nesac\n')
    (bindir / "psql").chmod(0o755)
    env = tmp_path / "nodus.env"
    env.write_text(
        "NODUS_DATABASE_URL=postgresql+psycopg://x:y@127.0.0.1:1/none\n"
        "NODUS_ASTERISK_DB_PASSWORD=pw\nNODUS_AMI_SECRET=s\n"
    )
    etc = tmp_path / "etc"
    r = subprocess.run(
        ["bash", str(ROOT / "deploy/asterisk-setup.sh"), "--etc", str(etc), "--env", str(env),
         "--odbc-ini", str(tmp_path / "odbc.ini"), "--agi-port", "4573", *extra],
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    return (etc / "pjsip.conf").read_text()


def test_setup_script_ports_and_dscp_from_settings(tmp_path):
    conf = _render(tmp_path, {"sip.udp_port": "5080", "sip.tcp_port": "5081",
                              "sip.dscp_signaling": '"cs3"'})  # fmt: skip
    assert "bind=0.0.0.0:5080" in conf and "bind=0.0.0.0:5081" in conf
    assert conf.count("tos=cs3") == 2 and "@" not in conf.replace("user_agent", "")


def test_setup_script_tcp_off_and_default_ports(tmp_path):
    conf = _render(tmp_path, {"sip.tcp_port": "0"})
    assert "transport-tcp" not in conf and "bind=0.0.0.0:5060" in conf and "tos=" not in conf
    conf = _render(tmp_path / "b", {"sip.udp_port": "70000"})  # мусор: остаётся 5060
    assert conf.count("bind=0.0.0.0:5060") == 2


def test_setup_script_cli_port_beats_setting(tmp_path):
    conf = _render(tmp_path, {"sip.udp_port": "5080"}, ["--sip-port", "5070"])
    assert conf.count("bind=0.0.0.0:5070") == 2 and "5080" not in conf


def test_blind_transfer_callerid_modes(admin):  # noqa: F811
    mk_ext(admin, "1001", "Переводящий")
    mk_ext(admin, "1002", "Целевой")
    with Session(admin.engine) as db:
        # по умолчанию: номер звонившего, подмены нет
        v = agi.handle_route(db, "internal", ["79001234567", "1002", "t1", "PJSIP/1001-0000000a"])
        assert "NODUS_CID_NUM" not in v
    set_setting(admin, "transfer.callerid_mode", "transferrer")
    with Session(admin.engine) as db:
        v = agi.handle_route(db, "internal", ["79001234567", "1002", "t2", "PJSIP/1001-0000000b"])
        assert v["NODUS_CID_NUM"] == "1001" and v["NODUS_CID_NAME"] == "Переводящий"
        assert v["NODUS_ACTION"] == "dial"  # внешний звонящий не отклонён: права переводящего
        # обычный звонок и неизвестный переводящий: подмены нет
        assert "NODUS_CID_NUM" not in agi.handle_route(db, "internal", ["1001", "1002", "t3", ""])
        v = agi.handle_route(db, "internal", ["1001", "1002", "t4", "PJSIP/trunk-1-0000000c"])
        assert "NODUS_CID_NUM" not in v
    assert put(admin, {"transfer.callerid_mode": "другой"}).status_code == 422


def test_callerid_string_keeps_number_and_fits_limit():
    from nodus.asterisk_sync import CALLERID_MAX, callerid_string

    assert callerid_string("Иванов Иван", "1001") == '"Иванов Иван" <1001>'
    long = callerid_string("Иванов Иван Иванович (бухгалтерия, второй этаж)", "1001")
    assert long.endswith(" <1001>") and long.startswith('"') and len(long) <= CALLERID_MAX
    assert callerid_string('Ив"ан <x>\n', "7000") == '"Иван x" <7000>'
    assert callerid_string("", "7000") == "<7000>"


def test_send_pai_setting_goes_to_endpoints(admin):  # noqa: F811
    from nodus import asterisk_sync as sync

    mk_ext(admin, "1005", "Тест PAI")
    with Session(admin.engine) as db:
        eps = sync.build(db)["endpoints"]
        assert eps and all(e.send_pai == "no" for e in eps)
    set_setting(admin, "sip.send_pai", "yes")
    with Session(admin.engine) as db:
        assert all(e.send_pai == "yes" for e in sync.build(db)["endpoints"])
    assert put(admin, {"sip.send_pai": "может"}).status_code == 422
