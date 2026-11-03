"""Мастер первоначальной настройки: ключ установки, определение значений, пачка добавочных.

Пока на станции нет ни одного пользователя и мастер не завершён, API мастера открыт по коду
установки (его печатает установщик или `nodus-cli setup-code`). Код хранится только в виде хэша.
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import secrets
import shutil
import socket
import subprocess
from datetime import timedelta
from pathlib import Path
from typing import Any
from zoneinfo import available_timezones

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.audit import write_audit
from nodus.models import (
    CallQueue,
    ConferenceRoom,
    Extension,
    IvrMenu,
    NumberRange,
    RingGroup,
    Setting,
    User,
)
from nodus.security import token_hash
from nodus.settings_store import get_setting

# Настройки, которые можно менять из мастера (всё остальное — только в «Настройках»).
KEYS = {
    "station.name", "station.timezone",
    "network.sip_bind", "network.local_nets", "network.wan_address",
    "network.rtp_start", "network.rtp_end", "calls.max_concurrent", "calls.pool_regular",
    "sip.udp_port", "sip.tcp_port", "sip.tls_port",
    "recordings.dir", "recordings.retention_days",
    "recordings.internal_mode", "recordings.external_mode",
    "auth.password_min_length", "antifraud.mode", "auth.cookie_secure",
}  # fmt: skip

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_FAILS = 10
FAIL_WINDOW = timedelta(minutes=10)
_fails: dict[str, list[Any]] = {}


class SetupError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _row(db: Session, key: str) -> Setting:
    return db.scalars(select(Setting).where(Setting.key == key)).one()


def is_open(db: Session) -> bool:
    if get_setting(db, "wizard.completed"):
        return False
    return not db.scalar(select(func.count()).select_from(User))


def new_code(db: Session) -> str | None:
    """Новый ключ установки (прежний перестаёт действовать). None — мастер уже закрыт."""
    if not is_open(db):
        return None
    raw = "".join(secrets.choice(ALPHABET) for _ in range(16))
    code = "-".join(raw[i : i + 4] for i in range(0, 16, 4))
    row = _row(db, "wizard.token_hash")
    row.value = token_hash(_norm(code))
    write_audit(db, "setup_code_issued", object_type="setting", object_id="wizard.token_hash")
    db.commit()
    return code


def _norm(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def check_code(db: Session, code: str | None, ip: str | None) -> None:
    """Проверка кода; после MAX_FAILS неудач с одного адреса — пауза на FAIL_WINDOW."""
    now = clock.utcnow()
    key = ip or "?"
    rec = _fails.get(key)
    if rec and now - rec[1] > FAIL_WINDOW:
        rec = None
        _fails.pop(key, None)
    if rec and rec[0] >= MAX_FAILS:
        raise SetupError(429, "Слишком много неверных кодов, подождите 10 минут")
    stored = str(get_setting(db, "wizard.token_hash") or "")
    ok = bool(stored and code) and hmac.compare_digest(stored, token_hash(_norm(code or "")))
    if ok:
        _fails.pop(key, None)
        return
    if key not in _fails and len(_fails) >= 1000:  # не растёт без предела
        _fails.clear()
    _fails[key] = [(rec[0] if rec else 0) + 1, rec[1] if rec else now]
    write_audit(db, "setup_code_failed", details={"setup": True}, ip=ip)
    db.commit()
    raise SetupError(401, "Неверный ключ установки")


def reset_limits() -> None:
    _fails.clear()


# ---- определение значений ------------------------------------------------------------------


def interfaces() -> list[dict[str, Any]]:
    try:
        out = subprocess.run(  # noqa: S603
            ["ip", "-j", "-4", "addr", "show"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        ).stdout
        data = json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    res: list[dict[str, Any]] = []
    for itf in data:
        if itf.get("ifname") == "lo":
            continue
        for a in itf.get("addr_info", []):
            try:
                net = ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network
            except (KeyError, ValueError):
                continue
            res.append({"name": itf["ifname"], "address": a["local"], "network": str(net)})
    return res


def system_timezone() -> str | None:
    try:
        name = Path("/etc/timezone").read_text().strip()
        if name:
            return name
    except OSError:
        pass
    try:
        parts = Path("/etc/localtime").resolve().parts
        if "zoneinfo" in parts:
            return "/".join(parts[parts.index("zoneinfo") + 1 :])
    except OSError:
        pass
    return None


def free_space(path: str) -> dict[str, Any]:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        u = shutil.disk_usage(p)
    except OSError:
        return {"path": path, "free_gb": None, "total_gb": None}
    return {
        "path": path,
        "free_gb": round(u.free / 2**30, 1),
        "total_gb": round(u.total / 2**30, 1),
    }


def asterisk_version() -> str | None:
    try:
        out = subprocess.run(  # noqa: S603
            ["asterisk", "-V"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=3,
            check=True,
        ).stdout.strip()
        return out or None
    except (OSError, subprocess.SubprocessError):
        return None


def detect(db: Session) -> dict[str, Any]:
    return {
        "hostname": socket.gethostname(),
        "interfaces": interfaces(),
        "timezone": system_timezone(),
        "timezones": sorted(available_timezones()),
        "disk": free_space(str(get_setting(db, "recordings.dir"))),
        "asterisk": asterisk_version(),
        "https": bool(get_setting(db, "auth.cookie_secure")),
    }


def current(db: Session) -> dict[str, Any]:
    return {k: get_setting(db, k) for k in sorted(KEYS)}


def ranges(db: Session) -> list[dict[str, Any]]:
    from nodus import numbering_service as ns

    rows = db.scalars(select(NumberRange).order_by(NumberRange.range_start))
    return [ns.range_view(db, r) for r in rows]


# ---- первые добавочные ---------------------------------------------------------------------


def _busy_numbers(db: Session) -> set[str]:
    busy = set(db.scalars(select(Extension.number).where(Extension.is_deleted.is_(False))))
    for model in (RingGroup, ConferenceRoom, CallQueue, IvrMenu):
        busy |= set(db.scalars(select(model.number)))
    return busy


def plan_numbers(db: Session, start: str, count: int) -> tuple[list[str], int]:
    """Свободные номера подряд от start внутри диапазонов номерного плана.

    Занятые пропускаются, между диапазонами одной длины — переход к следующему.
    Возвращает (номера, сколько всего свободно от start): предел — только сами диапазоны.
    """
    if not start.isdigit() or len(start) > 32:
        raise SetupError(422, "Начальный номер: только цифры")
    if count < 1:
        raise SetupError(422, "Количество должно быть не меньше одного")
    busy = _busy_numbers(db)
    width = len(start)
    rows = db.execute(
        select(NumberRange.range_start, NumberRange.range_end)
        .where(func.char_length(NumberRange.range_start) == width, NumberRange.range_end >= start)
        .order_by(NumberRange.range_start)
    ).all()
    picked: list[str] = []
    free_total = 0
    for lo, hi in rows:
        n, end = max(int(lo), int(start)), int(hi)
        while n <= end:
            s = str(n).zfill(width)
            if s not in busy:
                free_total += 1
                if len(picked) < count:
                    picked.append(s)
            n += 1
    return picked, free_total


def name_for(template: str, number: str) -> str:
    name = (template or "{n}").replace("{n}", number).strip()
    if not name or len(name) > 128:
        raise SetupError(422, "Имя: от 1 до 128 знаков")
    return name


def finish(db: Session, login: str, full_name: str | None, password: str, ip: str | None) -> User:
    from nodus import auth_service as svc
    from nodus.models import Role
    from nodus.security import hash_password

    login = login.strip()
    if not 3 <= len(login) <= 64 or not all(c.isalnum() or c in "._-" for c in login):
        raise SetupError(422, "Логин: 3–64 знака, латиница, цифры и . _ -")
    try:
        svc.check_password_policy(db, password, login)
    except svc.PolicyError as e:
        raise SetupError(422, str(e)) from e
    role_id = db.scalar(select(Role.id).where(Role.name == "administrator"))
    user = User(login=login, full_name=(full_name or "").strip() or None, role_id=role_id,
                password_hash=hash_password(password), must_change_password=False)  # fmt: skip
    db.add(user)
    db.flush()
    _row(db, "wizard.completed").value = True
    _row(db, "wizard.token_hash").value = ""
    write_audit(db, "admin_created_wizard", object_type="user", object_id=user.id,
                details={"login": login, "setup": True}, ip=ip)  # fmt: skip
    db.commit()
    return user
