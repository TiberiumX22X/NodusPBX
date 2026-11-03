"""Отчёт для поддержки: один zip с состоянием станции и журналами.

Пароли, ключи и токены не попадают: из настроек выбрасываются секретные ключи, из строк
журналов вычищаются значения password/secret/token и дайджесты авторизации SIP.
"""

from __future__ import annotations

import io
import json
import logging
import platform
import re
import shutil
import socket
import zipfile
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import __version__, clock, cores_service, diag_service
from nodus import maintenance_service as ms
from nodus.models import AuditLog, Cdr, Device, Event, Extension, PsContact, Setting

log = logging.getLogger("nodus.support")
SECRET_KEY = re.compile(r"(secret|password|passwd|token|private|_key|api_key|credential)", re.I)
_SCRUB = [
    (re.compile(r"(?i)\b(password|passwd|secret|token|md5_cred|auth_token)(\s*[=:]\s*)\S+"),
     r"\1\2***"),
    (re.compile(r'(?i)\b(response|nonce|cnonce|opaque)="[^"]*"'), r'\1="***"'),
    (re.compile(r"(?i)(Authorization:|Proxy-Authorization:)\s*.*"), r"\1 ***"),
]  # fmt: skip
LOG_LINES = 2000


def scrub(text: str) -> str:
    for rx, rep in _SCRUB:
        text = rx.sub(rep, text)
    return text


def _settings(db: Session) -> dict[str, Any]:
    out = {}
    for s in db.scalars(select(Setting).order_by(Setting.key)):
        out[s.key] = "***" if SECRET_KEY.search(s.key) else s.value
    return out


def _disk() -> dict[str, Any]:
    out = {}
    for p in ("/", "/var/lib/nodus", "/var/lib/asterisk", "/var/spool/asterisk"):
        try:
            u = shutil.disk_usage(p)
        except OSError:
            continue
        out[p] = {"total_mb": u.total >> 20, "free_mb": u.free >> 20}
    return out


def _uptime() -> str:
    try:
        with open("/proc/uptime", encoding="ascii") as f:
            return str(timedelta(seconds=int(float(f.read().split()[0]))))
    except (OSError, ValueError):
        return ""


def summary(db: Session) -> dict[str, Any]:
    now = clock.utcnow()
    ts = int(now.timestamp())
    day = now - timedelta(days=1)
    by = dict(
        db.execute(
            select(Cdr.disposition, func.count())
            .where(Cdr.started_at > day)
            .group_by(Cdr.disposition)
        ).all()
    )
    return {
        "created_at": now.isoformat(),
        "version": __version__,
        "host": socket.gethostname(),
        "os": platform.platform(),
        "python": platform.python_version(),
        "uptime": _uptime(),
        "disk": _disk(),
        "extensions": db.scalar(select(func.count()).select_from(Extension).where(
            Extension.is_deleted.is_(False))),
        "devices": db.scalar(select(func.count()).select_from(Device)),
        "registered_contacts": db.scalar(select(func.count()).select_from(PsContact).where(
            PsContact.expiration_time > ts)),
        "calls_last_24h_by_result": by,
    }  # fmt: skip


def _services() -> list[dict[str, Any]]:
    try:
        return diag_service.all_status()
    except Exception:  # noqa: BLE001
        log.warning("Состояние служб недоступно", exc_info=True)
        return []


def _events(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(Event).order_by(Event.last_at.desc()).limit(200))
    return [
        {"at": e.at.isoformat(), "last_at": e.last_at.isoformat(), "level": e.level,
         "source": e.source, "code": e.code, "title": e.title, "count": e.count,
         "resolved": e.resolved_at is not None}
        for e in rows
    ]  # fmt: skip


def _audit(db: Session) -> list[dict[str, Any]]:
    rows = db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(300))
    return [
        {"at": a.at.isoformat(), "user_id": a.user_id, "action": a.action,
         "object": f"{a.object_type or ''} {a.object_id or ''}".strip(), "ip": a.ip_address}
        for a in rows
    ]  # fmt: skip


def _contacts(db: Session) -> list[dict[str, Any]]:
    ts = int(clock.utcnow().timestamp())
    rows = db.scalars(select(PsContact).where(PsContact.expiration_time > ts))
    return [{"endpoint": c.endpoint, "address": c.via_addr, "user_agent": c.user_agent}
            for c in rows]  # fmt: skip


def _log(db: Session, source: str) -> str:
    try:
        lines = ms.read_log(db, source, lines=LOG_LINES, contains="", level="")
    except ms.MaintError as e:
        return f"Журнал недоступен: {e}\n"
    return scrub("\n".join(lines)) + "\n"


def build(db: Session) -> bytes:
    """Готовый zip в памяти."""
    parts = {
        "summary.json": summary(db),
        "services.json": _services(),
        "settings.json": _settings(db),
        "registrations.json": _contacts(db),
        "events.json": _events(db),
        "audit.json": _audit(db),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, json.dumps(data, ensure_ascii=False, indent=2, default=str))
        z.writestr("log-asterisk.txt", _log(db, "asterisk"))
        z.writestr("log-nodus.txt", _log(db, "nodus"))
        for name, text in cores_service.traces().items():  # падения Asterisk (без самих дампов)
            z.writestr(f"crashes/{name}", text)
        z.writestr(
            "README.txt",
            "Отчёт для поддержки NodusPBX. Пароли, ключи и токены вычищены.\n"
            "summary.json — версия, диски, число добавочных и звонков за сутки;\n"
            "services.json — состояние служб; settings.json — настройки станции;\n"
            "registrations.json — зарегистрированные телефоны; events.json — события;\n"
            "audit.json — последние действия в портале; log-*.txt — хвосты журналов;\n"
            "crashes/ — трассировки последних падений Asterisk (сами дампы не включаются).\n",
        )
    return buf.getvalue()
