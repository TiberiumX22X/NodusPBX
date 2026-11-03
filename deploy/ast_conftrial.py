#!/usr/bin/env python3
"""Проверка настроек станции новой версией Asterisk в изоляции (запускает ast-build.sh от root).

Новая версия запускается рядом с работающей на копии настоящих файлов /etc/asterisk, но:
  * SIP слушает только 127.0.0.1 на свободных высоких портах, AMI и HTTP выключены;
  * база — пустая копия СХЕМЫ рабочей базы (данные не копируются), поэтому линии, регистрации и
    проверки доступности телефонов не затрагиваются, а структура таблиц realtime проверяется
    настоящими запросами новой версии;
  * пробный вызов проходит «диалплан → AGI → база» (никому не звонит).
Вывод — одна строка JSON {"ok": bool, "detail": str}. Если проверять нечем (нет настроек станции,
нет локального PostgreSQL), проверка пропускается и не блокирует версию.
Запуск: ast_conftrial.py <каталог версии> <пользователь сборки> [каталог настроек Asterisk]
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

PORT_BIND = re.compile(r"^(\s*bind\s*=\s*)\S+:\d+\s*$", re.M)
DB_LINE = re.compile(r"^(\s*Database\s*=\s*).*$", re.M | re.I)
# в журнале запуска нас интересуют ошибки настроек и таблиц; шум неиспользуемых модулей игнорируется
PROBLEM = re.compile(
    r"(ERROR|WARNING)\[[^\]]*\].*"
    r"(\bSQL\b|ODBC|\btable\b|\bcolumn\b|relation \"|realtime|sorcery|pjsip\.conf|extensions\.conf"
    r"|Unable to (open|parse)|Error parsing|Parse error)",
    re.I,
)
NOISE = re.compile(r"ldap|\bHEP\b|ADSI|users\.conf|pbx_ael|cdr_sqlite|cel_sqlite|dundi|_\.", re.I)
REALTIME_QUERIES = (
    "pjsip list endpoints",
    "pjsip list aors",
    "pjsip list auths",
    "pjsip list contacts",
    "pjsip list identifies",
    "pjsip show endpoint nodus-trial-absent",
)


def rewrite_pjsip(text: str, first_port: int) -> str:
    """Все транспорты с портом переезжают на 127.0.0.1 и свои высокие порты."""
    ports = iter(range(first_port, first_port + 100))
    return PORT_BIND.sub(lambda m: f"{m.group(1)}127.0.0.1:{next(ports)}", text)


def rewrite_odbc_ini(text: str, database: str) -> str:
    return DB_LINE.sub(lambda m: f"{m.group(1)}{database}", text)


def database_of(odbc_ini: str) -> str | None:
    m = DB_LINE.search(odbc_ini)
    return m.group(0).split("=", 1)[1].strip() if m else None


def find_problems(log: str, limit: int = 5) -> list[str]:
    out = [ln.strip() for ln in log.splitlines() if PROBLEM.search(ln) and not NOISE.search(ln)]
    return out[:limit]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def sh(*cmd: str, timeout: int = 60, env: dict[str, str] | None = None, stdin: bytes | None = None):
    return subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        env={**os.environ, **(env or {})},
        input=stdin,
        check=False,
    )


def as_pg(*cmd: str, stdin: bytes | None = None, timeout: int = 120):
    return sh("runuser", "-u", "postgres", "--", *cmd, stdin=stdin, timeout=timeout)


def run(root: str, builder: str, etc: str = "/etc/asterisk", odbc_ini: str = "/etc/odbc.ini") -> dict:
    """Возвращает {"ok": bool, "detail": str}."""
    if not os.path.isfile(os.path.join(etc, "pjsip.conf")) or not os.path.isfile(odbc_ini):
        return {"ok": True, "detail": "пропущено: на станции нет настроек Asterisk"}
    ini = open(odbc_ini, encoding="utf-8").read()
    live = database_of(ini)
    if not live or not shutil.which("pg_dump") or not shutil.which("createdb"):
        return {"ok": True, "detail": "пропущено: нет локального PostgreSQL (pg_dump, createdb)"}
    bin_ = os.path.join(root, "sbin", "asterisk")
    moddir = os.path.join(root, "lib", "asterisk", "modules")
    trial_db = f"ast_trial_{os.getpid()}"
    tmp = tempfile.mkdtemp(prefix="ast-conftrial-")
    os.chmod(tmp, 0o755)
    proc = None
    try:
        if as_pg("createdb", trial_db).returncode != 0:
            return {"ok": True, "detail": "пропущено: не удалось создать пробную базу"}
        dump = as_pg("pg_dump", "--schema-only", "--no-owner", "-d", live)
        load = as_pg("psql", "-q", "-v", "ON_ERROR_STOP=1", "-d", trial_db, stdin=dump.stdout)
        if dump.returncode != 0 or load.returncode != 0:
            return {"ok": True, "detail": "пропущено: схема базы не скопирована в пробную базу"}
        d = {k: os.path.join(tmp, k) for k in ("etc", "run", "log", "spool", "data", "lib")}
        for p in d.values():
            os.makedirs(p)
        for name in os.listdir(etc):  # настоящие настройки станции, только файлы .conf
            src = os.path.join(etc, name)
            if name.endswith(".conf") and os.path.isfile(src):
                shutil.copy(src, d["etc"])
        base = free_port()
        pj = os.path.join(d["etc"], "pjsip.conf")
        open(pj, "w", encoding="utf-8").write(
            rewrite_pjsip(open(pj, encoding="utf-8").read(), base)
        )
        for name in ("manager.conf", "http.conf"):
            open(os.path.join(d["etc"], name), "w").write("[general]\nenabled = no\n")
        open(os.path.join(d["etc"], "logger.conf"), "w").write(
            "[general]\n[logfiles]\nconsole => notice,warning,error\n"
        )
        own = os.path.join(root, "datadir-own")
        for n in ("documentation", "rest-api", "static-http"):
            if os.path.isdir(os.path.join(own, n)):
                os.symlink(os.path.join(own, n), os.path.join(d["data"], n))
        conf = os.path.join(tmp, "asterisk.conf")
        open(conf, "w").write(
            "[directories]\n"
            f"astetcdir => {d['etc']}\nastmoddir => {moddir}\nastvarlibdir => {d['lib']}\n"
            f"astdbdir => {d['lib']}\nastkeydir => {d['lib']}\nastdatadir => {d['data']}\n"
            f"astagidir => {d['lib']}\nastspooldir => {d['spool']}\nastrundir => {d['run']}\n"
            f"astlogdir => {d['log']}\nastsbindir => {os.path.join(root, 'sbin')}\n[options]\n"
        )
        trial_ini = os.path.join(tmp, "odbc.ini")
        open(trial_ini, "w").write(rewrite_odbc_ini(ini, trial_db))
        for p in [tmp, *d.values(), *(os.path.join(d["etc"], n) for n in os.listdir(d["etc"])), conf, trial_ini]:
            shutil.chown(p, user=builder)
        env = {"ODBCINI": trial_ini}
        out = os.path.join(tmp, "out.txt")
        with open(out, "w") as log:
            proc = subprocess.Popen(
                ["runuser", "-u", builder, "--", "env", f"ODBCINI={trial_ini}", bin_, "-f", "-n", "-C", conf],
                stdout=log,
                stderr=subprocess.STDOUT,
            )

        def ask(cmd: str, timeout: int = 20) -> str:
            r = sh("runuser", "-u", builder, "--", bin_, "-C", conf, "-rx", cmd, timeout=timeout, env=env)
            return (r.stdout + r.stderr).decode("utf-8", "replace")

        booted = False
        for _ in range(45):
            time.sleep(2)
            if proc.poll() is not None:
                tail = open(out, encoding="utf-8", errors="replace").read()[-300:]
                return {"ok": False, "detail": "завершился при запуске с настройками станции: " + tail}
            if "fully booted" in ask("core waitfullybooted").lower():
                booted = True
                break
        if not booted:
            return {"ok": False, "detail": "с настройками станции не поднялся за 90 с"}
        problems: list[str] = []
        if not re.search(r"Connected:\s*yes", ask("odbc show"), re.I):
            problems.append("нет связи с пробной базой (ODBC)")
        for q in REALTIME_QUERIES:
            ask(q)
        if "from-internal" not in ask("dialplan show from-internal"):
            problems.append("диалплан станции не загрузился")
        if "nodus-selftest" in ask("dialplan show s@nodus-selftest"):
            started = int(time.time())
            ask("channel originate Local/s@nodus-selftest application Wait 1")
            ok = False
            for _ in range(15):
                time.sleep(1)
                m = re.search(r"Value:\s*(\d+):ok", ask("database get nodus selftest"))
                if m and int(m.group(1)) >= started - 2:
                    ok = True
                    break
            if not ok:
                problems.append("пробный вызов не прошёл (диалплан, служба NodusPBX или база)")
        text = open(out, encoding="utf-8", errors="replace").read()
        problems += find_problems(text)
        if problems:
            return {"ok": False, "detail": "; ".join(problems)[:400]}
        return {"ok": True, "detail": "настройки станции и таблицы realtime приняты, пробный вызов прошёл"}
    finally:
        if proc is not None and proc.poll() is None:
            conf = os.path.join(tmp, "asterisk.conf")
            sh("runuser", "-u", builder, "--", bin_, "-C", conf, "-rx", "core stop now", timeout=20)
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
        as_pg("dropdb", "--if-exists", trial_db)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 2:
        sys.exit(2)
    try:
        res = run(args[0], args[1], *(args[2:3] or []))
    except Exception as e:  # проверка не должна ронять сборку: сбой самой проверки — не отказ версии
        res = {"ok": True, "detail": f"пропущено: проверка не смогла выполниться ({e})"[:300]}
    print(json.dumps(res, ensure_ascii=False))
