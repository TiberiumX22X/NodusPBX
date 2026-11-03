"""Диагностика из портала: состояние и перезапуск служб, запросы Asterisk только на чтение.

Запросы Asterisk — закрытый список готовых команд (две с одним проверенным аргументом);
произвольные команды не принимаются. Службы: закрытый список, перезапуск выполняет помощник root."""

from __future__ import annotations

import asyncio
import re
import subprocess
from typing import Any

from nodus.ami import AmiError
from nodus.maintenance_service import MaintError, ami_factory

MAX_OUTPUT = 200_000
ARG = re.compile(r"[0-9A-Za-z_.-]{1,40}")

# id: (название, команда, нужен ли аргумент, подсказка про аргумент)
QUERIES: dict[str, tuple[str, str, str | None]] = {
    "version": ("Версия Asterisk", "core show version", None),
    "uptime": ("Время работы", "core show uptime", None),
    "channels": ("Активные каналы", "core show channels", None),
    "calls": ("Число звонков", "core show calls", None),
    "endpoints": ("Все абоненты (endpoints)", "pjsip show endpoints", None),
    "contacts": ("Регистрации телефонов (contacts)", "pjsip show contacts", None),
    "transports": ("Транспорты SIP", "pjsip show transports", None),
    "registrations": ("Регистрации на внешних линиях", "pjsip show registrations", None),
    "endpoint": ("Один абонент", "pjsip show endpoint {arg}", "Номер или имя абонента"),
    "queues": ("Очереди", "queue show", None),
    "confbridges": ("Конференции", "confbridge list", None),
    "hints": ("Подсказки BLF (hints)", "core show hints", None),
    "odbc": ("Связь с базой (ODBC)", "odbc show", None),
    "channel": (
        "Один канал",
        "core show channel {arg}",
        "Имя канала, например PJSIP/1001-0000001a",
    ),
}

UNITS: dict[str, dict[str, Any]] = {
    "nodus": {"title": "Портал и API", "unit": "nodus.service", "work": True},
    "nodus-agi": {
        "title": "Служба AGI (маршрутизация звонков, архив)",
        "unit": "nodus-agi.service",
        "work": True,
    },
    "asterisk": {"title": "Asterisk (телефония)", "unit": "asterisk.service", "work": True},
    "postgresql": {"title": "PostgreSQL (база)", "unit": "postgresql.service", "work": False},
    "keepalived": {
        "title": "keepalived (общий адрес)",
        "unit": "keepalived.service",
        "work": False,
    },
}


def catalog() -> list[dict[str, Any]]:
    return [{"id": k, "title": t, "needs_arg": a is not None, "arg_hint": a or ""}
            for k, (t, _c, a) in QUERIES.items()]  # fmt: skip


def build_command(qid: str, arg: str = "") -> str:
    if qid not in QUERIES:
        raise MaintError("Такого запроса нет в списке", 404)
    _title, cmd, hint = QUERIES[qid]
    if hint is None:
        return cmd
    arg = arg.strip()
    if not ARG.fullmatch(arg):
        raise MaintError("Аргумент: латиница, цифры, точка, дефис и _ (до 40 знаков)", 422)
    return cmd.format(arg=arg)


async def _ask(command: str) -> str:
    ami = ami_factory()
    await ami.connect()
    try:
        return await ami.command(command)
    finally:
        await ami.close()


def run_query(qid: str, arg: str = "") -> dict[str, Any]:
    command = build_command(qid, arg)
    try:
        out = asyncio.run(_ask(command))
    except AmiError as e:
        raise MaintError(str(e), 503) from e
    except (OSError, RuntimeError) as e:
        raise MaintError(f"Нет связи с Asterisk: {e}", 503) from e
    cut = len(out) > MAX_OUTPUT
    return {"command": command, "output": out[:MAX_OUTPUT], "truncated": cut}


def unit_status(key: str) -> dict[str, Any]:
    meta = UNITS[key]
    base = {"id": key, "title": meta["title"], "work": meta["work"]}
    try:
        r = subprocess.run(  # noqa: S603
            ["systemctl", "show", meta["unit"], "-p", "LoadState", "-p", "ActiveState",  # noqa: S607
             "-p", "SubState", "-p", "ActiveEnterTimestamp", "-p", "NRestarts", "-p", "MainPID"],
            capture_output=True, text=True, timeout=5, check=False,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return base | {"available": False}
    vals = dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)
    if not vals or vals.get("LoadState") == "not-found":
        return base | {"available": False, "state": "нет такой службы"}
    return base | {
        "available": True,
        "active": vals.get("ActiveState", "unknown"),
        "sub": vals.get("SubState", ""),
        "since": vals.get("ActiveEnterTimestamp", ""),
        "restarts": int(vals.get("NRestarts") or 0),
        "pid": int(vals.get("MainPID") or 0),
    }


def all_status() -> list[dict[str, Any]]:
    return [unit_status(k) for k in UNITS]
