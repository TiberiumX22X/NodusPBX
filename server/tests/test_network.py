# ruff: noqa: S603, S607
import os
import subprocess
from pathlib import Path

from tests.test_phones import admin, set_setting  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def put(c, values):
    return c.put("/api/settings", json={"values": values})


def test_network_validation(admin):  # noqa: F811
    assert put(admin, {"network.sip_bind": "не адрес"}).status_code == 422
    assert put(admin, {"network.sip_bind": "10.1.1.5"}).status_code == 200
    assert put(admin, {"network.wan_address": "999.1.1.1"}).status_code == 422
    assert put(admin, {"network.wan_address": ""}).status_code == 200  # пусто — без внешнего адреса
    assert put(admin, {"network.local_nets": ["10.0.0.0/8", "нет"]}).status_code == 422
    assert put(admin, {"network.local_nets": ["10.0.0.0/8"]}).status_code == 200
    assert put(admin, {"network.rtp_start": 30000}).status_code == 422  # начало больше конца
    assert put(admin, {"network.rtp_start": 12000, "network.rtp_end": 12100}).status_code == 422
    # 101 порт < 2 × 150 звонков
    ok = put(admin, {"network.rtp_start": 12000, "network.rtp_end": 12400})
    assert ok.status_code == 200, ok.text
    assert put(admin, {"calls.max_concurrent": 300}).status_code == 422  # диапазон мал для 300


def test_setup_script_renders_network(tmp_path):
    """asterisk-setup.sh без базы подставляет значения по умолчанию; с базой — настройки."""
    env = tmp_path / "nodus.env"
    env.write_text(
        "NODUS_DATABASE_URL=postgresql+psycopg://x:y@127.0.0.1:1/none\n"
        "NODUS_ASTERISK_DB_PASSWORD=pw\nNODUS_AMI_SECRET=s\n"
    )
    etc = tmp_path / "etc"
    r = subprocess.run(
        ["bash", str(ROOT / "deploy/asterisk-setup.sh"), "--etc", str(etc), "--env", str(env),
         "--odbc-ini", str(tmp_path / "odbc.ini"), "--agi-port", "4573"],
        capture_output=True, text=True, env={**os.environ}, timeout=60,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    conf = (etc / "pjsip.conf").read_text()
    assert "bind=0.0.0.0:5060" in conf and "@NET@" not in conf and "@SIP_BIND@" not in conf
    assert "external_media_address" not in conf  # внешний адрес не задан
    assert "rtpstart=10000" in (etc / "rtp.conf").read_text()


def test_setup_script_nat_from_settings(tmp_path):
    """Подставной psql отдаёт настройки: в конфигурацию попадают локальные сети и внешний адрес."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    answers = {
        "network.sip_bind": '"10.1.1.5"',
        "network.wan_address": '"203.0.113.7"',
        "network.local_nets": '["10.0.0.0/8", "192.168.0.0/16"]',
        "network.rtp_start": "12000",
        "network.rtp_end": "12400",
    }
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
         "--odbc-ini", str(tmp_path / "odbc.ini"), "--agi-port", "4573"],
        capture_output=True, text=True, timeout=60,
        env={**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}"},
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    conf = (etc / "pjsip.conf").read_text()
    assert conf.count("bind=10.1.1.5:5060") == 2  # udp и tcp
    assert conf.count("external_media_address=203.0.113.7") == 2
    assert conf.count("local_net=192.168.0.0/16") == 2
    assert "rtpstart=12000" in (etc / "rtp.conf").read_text()
    assert "rtpend=12400" in (etc / "rtp.conf").read_text()


def test_setup_script_adds_base_config_and_samples(tmp_path):
    """Нет asterisk.conf и образцов — создаются; готовые файлы NodusPBX образцами не заменяются."""
    samples = tmp_path / "samples"
    samples.mkdir()
    for n in ("asterisk.conf.sample", "queues.conf.sample", "pjsip.conf.sample",
              "cdr_odbc.conf.sample", "README.txt"):  # fmt: skip
        (samples / n).write_text("образец " + n)
    env = tmp_path / "nodus.env"
    env.write_text(
        "NODUS_DATABASE_URL=postgresql+psycopg://x:y@127.0.0.1:1/none\n"
        "NODUS_ASTERISK_DB_PASSWORD=pw\nNODUS_AMI_SECRET=s\n"
    )
    etc = tmp_path / "etc"
    cmd = ["bash", str(ROOT / "deploy/asterisk-setup.sh"), "--etc", str(etc), "--env", str(env),
           "--odbc-ini", str(tmp_path / "odbc.ini"), "--agi-port", "4573"]  # fmt: skip
    for _ in range(2):  # повторный запуск ничего не портит
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                           env={**os.environ, "NODUS_AST_SAMPLES": str(samples)})  # fmt: skip
        assert r.returncode == 0, r.stderr
    ac = (etc / "asterisk.conf").read_text()
    assert "astetcdir => /etc/asterisk" in ac and "образец" not in ac
    assert (etc / "queues.conf").read_text() == "образец queues.conf.sample"
    assert "образец" not in (etc / "pjsip.conf").read_text()  # файл станции не заменён
    assert not (etc / "cdr_odbc.conf").exists() and not (etc / "README.txt").exists()
    assert "noload=cel_odbc.so" in (etc / "modules.conf").read_text()
    assert "noload=pbx_dundi.so" in (etc / "modules.conf").read_text()  # DUNDi не нужен
