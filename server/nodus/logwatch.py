"""Контроль входов, перезагрузок и размера журналов → события.

Входы: всплеск неудач за 5 минут (подбор пароля) и вход администратора из сети, откуда он раньше
не входил. Перезагрузка: если станция запустилась заново, а из портала это не просили, —
питание, сбой ядра или чужая команда. Журналы: Asterisk и системный журнал растут, пока не
съедят диск, — предупреждаем заранее.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import auth_service, clock, events_service
from nodus.models import AuditLog, Event, User
from nodus.settings_store import get_setting, merge_json

FAIL_ACTIONS = ("login_failed", "totp_failed", "login_throttled")
BURST_WINDOW = timedelta(minutes=5)
BURST_QUIET = timedelta(minutes=10)  # столько без неудач — событие закрывается
KNOWN_DAYS = 90  # «знакомая» сеть: был вход за это время
NEW_NET_KEEP = timedelta(days=7)  # событие о новой сети закрывается само
SCAN_MAX = 500
BOOT_ID = "/proc/sys/kernel/random/boot_id"
REBOOT_GRACE = timedelta(minutes=30)  # запрошенная перезагрузка должна случиться за это время
REBOOT_KEEP = timedelta(hours=24)
LOG_DIRS = ("/var/log/asterisk", "/var/log/journal")
LOGS_EVERY = 20  # проверок по 30 с между замерами размера журналов (≈10 минут)

_logs_tick = [LOGS_EVERY - 1]


def network_of(ip: str | None) -> str | None:
    """Сеть входа: /24 для IPv4, /64 для IPv6 (домашний провайдер меняет адрес внутри сети)."""
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    bits = 24 if addr.version == 4 else 64
    return str(ipaddress.ip_network(f"{addr}/{bits}", strict=False))


def _burst(db: Session, now: Any) -> None:
    limit = int(get_setting(db, "security.fail_burst"))
    if limit <= 0:
        events_service.resolve(db, "login_burst")
        return
    ips = db.execute(
        select(AuditLog.ip_address, func.count()).where(
            AuditLog.action.in_(FAIL_ACTIONS), AuditLog.at >= now - BURST_WINDOW)
        .group_by(AuditLog.ip_address).order_by(func.count().desc())
    ).all()  # fmt: skip
    total = sum(n for _, n in ips)
    if total >= limit:
        top = ", ".join(f"{ip or '?'} — {n}" for ip, n in ips[:3])
        events_service.emit(
            db, "auth", "login_burst",
            f"Много неудачных входов в портал: {total} за 5 минут ({top})",
            level="warning", details={"count": total, "top": [[ip, n] for ip, n in ips[:5]]},
            recovery_managed=True,
        )  # fmt: skip
        return
    recent = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.action.in_(FAIL_ACTIONS), AuditLog.at >= now - BURST_QUIET))  # fmt: skip
    if not recent:
        events_service.resolve(db, "login_burst")


def _new_networks(db: Session, now: Any) -> None:
    state = get_setting(db, "health.state") or {}
    top = db.scalar(select(func.max(AuditLog.id))) or 0
    cursor = state.get("login_cursor")
    if cursor is None:  # первый запуск: прошлые входы не разбираем
        merge_json(db, "health.state", login_cursor=top)
        return
    rows = db.execute(
        select(AuditLog.id, AuditLog.user_id, AuditLog.ip_address).where(
            AuditLog.action == "login_ok", AuditLog.id > cursor, AuditLog.id <= top)
        .order_by(AuditLog.id).limit(SCAN_MAX)
    ).all()  # fmt: skip
    if len(rows) == SCAN_MAX:
        top = rows[-1][0]
    since = now - timedelta(days=KNOWN_DAYS)
    admins: dict[int, bool] = {}
    for row_id, user_id, ip in rows:
        net = network_of(ip)
        user = db.get(User, user_id) if user_id else None
        if net is None or user is None:
            continue
        if user_id not in admins:
            admins[user_id] = "users.manage" in auth_service.permission_codes(db, user)
        if not admins[user_id]:
            continue
        before = db.scalars(select(AuditLog.ip_address).where(
            AuditLog.action == "login_ok", AuditLog.user_id == user_id, AuditLog.id < row_id,
            AuditLog.at >= since).distinct())  # fmt: skip
        known = {n for n in map(network_of, before) if n}
        if known and net not in known:
            events_service.emit(
                db, "auth", "admin_new_network",
                f"Администратор «{user.login}» вошёл из новой сети {net} (адрес {ip})",
                level="warning", dedupe_key=f"{user_id}:{net}",
                details={"user": user.login, "ip": ip, "network": net},
            )  # fmt: skip
    merge_json(db, "health.state", login_cursor=top)
    stale = db.scalars(select(Event).where(
        Event.code == "admin_new_network", Event.resolved_at.is_(None),
        Event.last_at < now - NEW_NET_KEEP))  # fmt: skip
    for ev in stale:
        ev.resolved_at = now


def check_logins(db: Session) -> None:
    now = clock.utcnow()
    _burst(db, now)
    _new_networks(db, now)


def expect_reboot(db: Session) -> None:
    """Отметить, что перезагрузку запросили из портала (вызывается до отправки команды)."""
    merge_json(db, "health.state", expected_reboot=clock.utcnow().isoformat())


def _boot_id() -> str | None:
    try:
        with open(BOOT_ID, encoding="ascii") as f:
            return f.read().strip() or None
    except OSError:
        return None


def check_boot(db: Session) -> None:
    now = clock.utcnow()
    boot = _boot_id()
    if boot is None:
        return
    host = socket.gethostname()
    state = get_setting(db, "health.state") or {}
    ids = dict(state.get("boot_ids") or {})
    prev = ids.get(host)
    if prev != boot:
        ids[host] = boot
        asked = state.get("expected_reboot")
        merge_json(db, "health.state", boot_ids=ids, expected_reboot=None)
        if prev is not None:
            planned = False
            if asked:
                planned = now - datetime.fromisoformat(asked) < REBOOT_GRACE
            if not planned:
                events_service.emit(
                    db, "system", "unexpected_reboot",
                    f"Станция «{host}» перезагрузилась без команды из портала "
                    "(пропадало питание или сбой системы)",
                    level="warning", dedupe_key=host, details={"host": host},
                )  # fmt: skip
        return
    old = db.scalars(select(Event).where(
        Event.code == "unexpected_reboot", Event.resolved_at.is_(None),
        Event.at < now - REBOOT_KEEP))  # fmt: skip
    for ev in old:
        ev.resolved_at = now


def dir_size(path: str) -> int:
    """Сколько байт занимают файлы каталога (без переходов по ссылкам)."""
    total = 0
    for root, _dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                continue
    return total


def logs_size_mb() -> int:
    return sum(dir_size(p) for p in LOG_DIRS) // (1024 * 1024)


def check_logs(db: Session) -> None:
    _logs_tick[0] += 1
    if _logs_tick[0] < LOGS_EVERY:
        return
    _logs_tick[0] = 0
    limit = int(get_setting(db, "logs.warn_mb"))
    mb = logs_size_mb()
    if limit > 0 and mb > limit:
        events_service.emit(
            db, "system", "logs_big",
            f"Журналы станции занимают {mb} МБ (порог {limit} МБ): проверьте ротацию",
            level="warning", details={"mb": mb, "limit": limit},
            recovery_managed=True,
        )  # fmt: skip
    else:
        events_service.resolve(db, "logs_big")
