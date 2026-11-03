"""Обслуживание: просмотр журналов и трассировка SIP.

Журнал Asterisk читается из файла (maintenance.asterisk_log), журнал службы портала — из journald.
Трассировка SIP: «pjsip set logger» по AMI; Asterisk пишет сообщения в тот же файл журнала,
портал запоминает смещение в файле на начало и конец трассировки и показывает только этот кусок.
Трассировка выключается сама (не дольше maintenance.trace_max_minutes).
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import re
import subprocess
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.models import Setting
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.maintenance")

LEVELS = ("ERROR", "WARNING", "NOTICE", "VERBOSE", "DEBUG")
MAX_LINES = 2000
TAIL_BYTES = 4 * 1024 * 1024
TRACE_CHUNK = 16 * 1024 * 1024
_LEVEL = re.compile(r"\]\s+([A-Z]+)\[")
_STAMP = re.compile(r"^\[\w{3} [ \d]\d \d\d:\d\d:\d\d\]")
_HEADER = re.compile(
    r"^\[(?P<t>[^\]]+)\]\s+VERBOSE\[\d+\](?:\[[^\]]*\])? res_pjsip_logger\.c: "
    r"<--- (?P<dir>Received|Transmitting) SIP (?P<kind>request|response) "
    r"\((?P<bytes>\d+) bytes\) (?:from|to) (?P<peer>\S+) --->$"
)
_CALL_ID = re.compile(r"^Call-ID:\s*(\S+)", re.IGNORECASE | re.MULTILINE)


class MaintError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def ami_factory() -> Ami:
    return Ami(*settings_from_env())


# ---- журналы ----------------------------------------------------------------------------


def _tail_bytes(path: str, max_bytes: int = TAIL_BYTES) -> str:
    try:
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError as e:
        raise MaintError(f"Журнал недоступен: {e.strerror or e}", 404) from e
    return data.decode("utf-8", "replace")


JOURNAL_UNITS = {"nodus": "nodus.service", "agi": "nodus-agi.service"}
# в журнале служб NodusPBX уровень стоит словом после даты: «… 12:00:00,123 WARNING nodus.x …»
_JOURNAL_LEVEL = {
    "ERROR": re.compile(r"\b(ERROR|CRITICAL)\b|Traceback \(most recent call last\)"),
    "WARNING": re.compile(r"\b(WARNING|ERROR|CRITICAL)\b|Traceback \(most recent call last\)"),
}


def filter_lines(
    text: str,
    *,
    lines: int,
    contains: str = "",
    level: str = "",
    journal_level: str = "",
) -> list[str]:
    out = text.splitlines()
    if journal_level in _JOURNAL_LEVEL:
        rx = _JOURNAL_LEVEL[journal_level]
        out = [x for x in out if rx.search(x)]
    if contains:
        needle = contains.lower()
        out = [x for x in out if needle in x.lower()]
    if level:
        out = [x for x in out if (m := _LEVEL.search(x)) and m[1] == level]
    return out[-lines:]


def read_log(db: Session, source: str, *, lines: int, contains: str, level: str) -> list[str]:
    lines = max(1, min(lines, MAX_LINES))
    if level and level not in LEVELS:
        raise MaintError("Уровень: " + ", ".join(LEVELS), 422)
    if source == "asterisk":
        path = str(get_setting(db, "maintenance.asterisk_log"))
        return filter_lines(_tail_bytes(path), lines=lines, contains=contains, level=level)
    if source in JOURNAL_UNITS:
        try:
            cmd = ["journalctl", "-u", JOURNAL_UNITS[source], "-n", "5000", "--no-pager"]
            r = subprocess.run(  # noqa: S603
                cmd, capture_output=True, text=True, timeout=15, check=False
            )
        except (OSError, subprocess.SubprocessError) as e:
            raise MaintError(f"Журнал службы недоступен: {e}", 503) from e
        if r.returncode != 0:
            why = r.stderr.strip()[:200] or "journalctl"
            raise MaintError("Журнал службы недоступен: " + why, 503)
        return filter_lines(r.stdout, lines=lines, contains=contains, level="", journal_level=level)
    raise MaintError("Источник: asterisk, nodus или agi", 422)


# ---- трассировка SIP ----------------------------------------------------------------------


async def _command(factory: Any, command: str) -> None:
    ami = factory()
    await ami.connect()
    try:
        res = await ami.action("Command", Command=command)
        if res.get("Response") == "Error":
            raise AmiError(res.get("Message", "Asterisk не выполнил команду"))
    finally:
        await ami.close()


def _run(command: str) -> None:
    try:
        asyncio.run(_command(ami_factory, command))
    except AmiError as e:
        raise MaintError(str(e), 503) from e
    except (OSError, RuntimeError) as e:
        raise MaintError(f"Нет связи с Asterisk: {e}", 503) from e


def _state_row(db: Session) -> Setting:
    row = db.scalar(select(Setting).where(Setting.key == "maintenance.sip_trace"))
    if row is None:
        raise MaintError("Нет настройки maintenance.sip_trace (выполните миграции)", 500)
    return row


def _log_size(db: Session) -> int:
    try:
        return os.path.getsize(str(get_setting(db, "maintenance.asterisk_log")))
    except OSError:
        return 0


def trace_state(db: Session) -> dict[str, Any]:
    st = dict(_state_row(db).value or {})
    now = clock.utcnow()
    until = st.get("until")
    st["on"] = bool(st.get("on"))
    left = 0
    if st["on"] and until:
        left = max(0, int((datetime.fromisoformat(until) - now).total_seconds()))
    st["seconds_left"] = left
    return st


def start_trace(db: Session, minutes: int, host: str = "") -> dict[str, Any]:
    cap = int(get_setting(db, "maintenance.trace_max_minutes"))
    if not 1 <= minutes <= cap:
        raise MaintError(f"Время трассировки: от 1 до {cap} минут", 422)
    host = host.strip()
    if host:
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError as e:
            raise MaintError("Адрес: IPv4 или IPv6, например 192.168.1.50", 422) from e
    _run(f"pjsip set logger host {host}" if host else "pjsip set logger on")
    start = _log_size(db)
    until = clock.utcnow() + timedelta(minutes=minutes)
    _state_row(db).value = {"on": True, "start": start, "end": None, "host": host,
                            "until": until.isoformat()}  # fmt: skip
    db.flush()
    return trace_state(db)


def stop_trace(db: Session) -> dict[str, Any]:
    st = dict(_state_row(db).value or {})
    if not st.get("on"):
        return trace_state(db)
    _run("pjsip set logger off")
    st.update(on=False, end=_log_size(db))
    _state_row(db).value = st
    db.flush()
    return trace_state(db)


def check_expiry(db: Session) -> bool:
    """Выключает трассировку, когда вышло время. True — выключили."""
    st = dict(_state_row(db).value or {})
    if not st.get("on") or not st.get("until"):
        return False
    if datetime.fromisoformat(st["until"]) > clock.utcnow():
        return False
    try:
        stop_trace(db)
    except MaintError:
        log.exception("Не удалось выключить трассировку SIP")
        return False
    return True


def parse_trace(text: str) -> list[dict[str, Any]]:
    """Разбирает журнал Asterisk на SIP-сообщения (по заголовкам res_pjsip_logger)."""
    msgs: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in text.splitlines():
        if _STAMP.match(line):
            cur = None
            m = _HEADER.match(line)
            if m:
                cur = {"time": m["t"], "direction": "in" if m["dir"] == "Received" else "out",
                       "kind": m["kind"], "bytes": int(m["bytes"]), "peer": m["peer"],
                       "lines": []}  # fmt: skip
                msgs.append(cur)
            continue
        if cur is not None:
            cur["lines"].append(line)
    for m in msgs:
        body = "\n".join(m.pop("lines")).strip("\n")
        m["text"] = body
        m["summary"] = body.split("\n", 1)[0] if body else ""
        cid = _CALL_ID.search(body)
        m["call_id"] = cid[1] if cid else ""
    return msgs


def trace_messages(db: Session, *, contains: str = "", limit: int = 300) -> list[dict[str, Any]]:
    st = _state_row(db).value or {}
    if "start" not in st:
        return []
    path = str(get_setting(db, "maintenance.asterisk_log"))
    start = int(st["start"])
    end = st.get("end")
    try:
        size = os.path.getsize(path)
        if size < start:  # журнал сменили (ротация): читаем с начала нового файла
            start = 0
        stop = min(int(end), size) if end is not None else size
        stop = max(stop, start)
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read(min(stop - start, TRACE_CHUNK))
    except OSError as e:
        raise MaintError(f"Журнал недоступен: {e.strerror or e}", 404) from e
    msgs = parse_trace(data.decode("utf-8", "replace"))
    if contains:
        needle = contains.lower()
        msgs = [m for m in msgs if needle in m["text"].lower()]
    return msgs[-max(1, min(limit, 1000)) :]


def trace_as_text(msgs: list[dict[str, Any]]) -> str:
    arrow = {"in": "<---", "out": "--->"}
    parts = [
        f"[{m['time']}] {arrow[m['direction']]} {m['kind']} {m['peer']} ({m['bytes']} байт)\n"
        f"{m['text']}\n"
        for m in msgs
    ]
    return "\n".join(parts)
