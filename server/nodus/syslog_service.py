"""Пересылка журнала действий и событий на внешний syslog-сервер (SIEM, Zabbix, rsyslog).

Формат RFC 5424. Новые записи берутся по курсору (id последней отправленной), поэтому после
сбоя связи ничего не теряется и не уходит дважды; при первом включении старые записи не
отправляются. UDP — без подтверждения, TCP — по строке на сообщение (разделитель «\\n»).
Пароли и токены из текста вычищает та же функция, что и для архива поддержки.
"""

from __future__ import annotations

import json
import socket
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import AuditLog, Event, User
from nodus.settings_store import get_setting, merge_json
from nodus.support_report import scrub

BATCH = 200
TIMEOUT = 4.0
MAX_MSG = 1200
FAC_AUTH, FAC_LOCAL0 = 4, 16
WARN_ACTIONS = ("login_failed", "totp_failed", "login_throttled", "account_locked")
SEVERITY = {"info": 6, "warning": 4, "error": 3}


class SyslogError(RuntimeError):
    status = 502  # сервер не принял сообщения


class NotConfigured(SyslogError):
    status = 422  # адрес не задан


def _clean(text: str) -> str:
    return scrub(" ".join(str(text).split()))[:MAX_MSG]


def _line(pri: int, at: datetime, host: str, msgid: str, text: str) -> str:
    stamp = at.astimezone(clock.utcnow().tzinfo).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    return f"<{pri}>1 {stamp} {host} nodus - {msgid} - {_clean(text)}"


def audit_line(row: AuditLog, login: str | None, host: str) -> str:
    sev = 4 if row.action in WARN_ACTIONS else 6
    parts = [f"user={login or '-'}", f"ip={row.ip_address or '-'}"]
    if row.object_type:
        parts.append(f"object={row.object_type}/{row.object_id or '-'}")
    if row.details:
        parts.append("details=" + json.dumps(row.details, ensure_ascii=False, default=str))
    return _line(FAC_AUTH * 8 + sev, row.at, host, row.action, " ".join(parts))


def event_line(ev: Event, host: str) -> str:
    return _line(
        FAC_LOCAL0 * 8 + SEVERITY.get(ev.level, 6), ev.at, host, ev.code, f"{ev.level}: {ev.title}"
    )


def deliver(host: str, port: int, proto: str, lines: list[str]) -> None:
    """Отправить сообщения; при недоступности сервера — SyslogError с понятным текстом."""
    if not lines:
        return
    try:
        infos = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM if proto == "tcp" else socket.SOCK_DGRAM
        )
    except OSError as e:
        raise SyslogError(f"Не удалось найти адрес {host}: {e}") from e
    family, kind, sproto, _name, addr = infos[0]
    try:
        with socket.socket(family, kind, sproto) as s:
            s.settimeout(TIMEOUT)
            if proto == "tcp":
                s.connect(addr)
                s.sendall(("\n".join(lines) + "\n").encode("utf-8"))
            else:
                for ln in lines:
                    s.sendto(ln.encode("utf-8")[:2000], addr)
    except OSError as e:
        raise SyslogError(f"Сервер {host}:{port} ({proto.upper()}) не принял сообщения: {e}") from e


def _target(db: Session) -> tuple[str, int, str]:
    return (
        str(get_setting(db, "syslog.host")).strip(),
        int(get_setting(db, "syslog.port")),
        str(get_setting(db, "syslog.protocol")),
    )


def _hostname() -> str:
    return socket.gethostname() or "nodus"


def send_test(db: Session) -> str:
    """Одно проверочное сообщение по текущим настройкам (не зависит от переключателя)."""
    host, port, proto = _target(db)
    if not host:
        raise NotConfigured("Адрес сервера не задан")
    line = _line(
        FAC_LOCAL0 * 8 + 6,
        clock.utcnow(),
        _hostname(),
        "test",
        "info: проверка пересылки журнала NodusPBX",
    )
    deliver(host, port, proto, [line])
    note = "отправлено" + (
        " (UDP не подтверждает получение: смотрите журнал сервера)"
        if proto == "udp"
        else " и принято сервером"
    )
    return f"Проверочное сообщение {note}"


def _top_ids(db: Session) -> tuple[int, int]:
    from sqlalchemy import func  # noqa: PLC0415

    return (
        db.scalar(select(func.max(AuditLog.id))) or 0,
        db.scalar(select(func.max(Event.id))) or 0,
    )


def forward(db: Session) -> int:
    """Отправить новые записи. Возвращает число отправленных; ошибка связи — SyslogError."""
    if not get_setting(db, "syslog.enabled"):
        return 0
    host, port, proto = _target(db)
    if not host:
        return 0
    state = get_setting(db, "syslog.state") or {}
    if "audit_id" not in state:  # первое включение: прошлое не пересылаем
        a, e = _top_ids(db)
        merge_json(db, "syslog.state", audit_id=a, event_id=e)
        return 0
    me = _hostname()
    audits = db.execute(
        select(AuditLog, User.login).outerjoin(User, User.id == AuditLog.user_id)
        .where(AuditLog.id > state["audit_id"]).order_by(AuditLog.id).limit(BATCH)
    ).all()  # fmt: skip
    events = db.scalars(
        select(Event).where(Event.id > state["event_id"]).order_by(Event.id).limit(BATCH)
    ).all()
    lines = [audit_line(r, login, me) for r, login in audits] + [event_line(e, me) for e in events]
    if not lines:
        return 0
    deliver(host, port, proto, lines)
    merge_json(
        db, "syslog.state",
        audit_id=audits[-1][0].id if audits else state["audit_id"],
        event_id=events[-1].id if events else state["event_id"],
        last_at=clock.utcnow().isoformat(), last_count=len(lines),
    )  # fmt: skip
    return len(lines)


def status(db: Session) -> dict[str, Any]:
    st = get_setting(db, "syslog.state") or {}
    return {
        "enabled": bool(get_setting(db, "syslog.enabled")),
        "last_at": st.get("last_at"),
        "last_count": st.get("last_count"),
    }
