"""Общие настройки и просмотр журнала действий."""

from __future__ import annotations

import ipaddress
import re
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from ldap3.operation.search import parse_filter
from pydantic import BaseModel
from sqlalchemy import func, select

from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import AuditLog, Setting, User
from nodus.provisioning import validate_networks

router = APIRouter(prefix="/api", tags=["admin"])
settings_edit = require_permission("settings.edit")
audit_view = require_permission("audit.view")

# Границы значений. Сами значения лежат в БД; здесь только защита от опасных вводов.
BOUNDS: dict[str, tuple[int, int]] = {
    "portal.port": (1024, 65535),
    "provisioning.http_port": (1024, 65535),
    "syslog.port": (1, 65535),
    "security.fail_burst": (0, 100000),
    "logs.warn_mb": (0, 1000000),
    "ldap.port": (1, 65535),
    "ldap.sync_hours": (0, 720),
    "onec.sync_hours": (0, 720),
    "transcribe.min_seconds": (0, 3600),
    "resources.interval_seconds": (0, 3600),
    "resources.keep_days": (1, 365),
    "resources.rss_warn_mb": (50, 1000000),
    "resources.growth_mb_day": (1, 1000000),
    "resources.fds_warn": (50, 1000000),
    "transcribe.days_back": (1, 365),
    "auth.password_min_length": (8, 128),
    "auth.password_max_age_days": (0, 3650),
    "auth.max_failed_attempts": (1, 100),
    "auth.lockout_minutes": (1, 10080),
    "auth.session_ttl_minutes": (5, 43200),
    "auth.idle_timeout_minutes": (0, 1440),
    "calls.max_concurrent": (1, 100000),
    "calls.pool_regular": (0, 100000),
    "os.rollback_seconds": (30, 900),
    "paging.sip_pool": (0, 100000),
    "paging.timeout": (5, 120),
    "paging.multicast_port": (1024, 65535),
    "paging.multicast_ttl": (1, 32),
    "recordings.retention_days": (1, 36500),
    "voicemail.keep_days": (1, 3650),
    "queues.sla_seconds": (5, 600),
    "sipguard.max_failures": (3, 1000),
    "sipguard.window_seconds": (30, 86400),
    "sipguard.ban_minutes": (0, 525600),
    "quality.loss_pct": (1, 50),
    "quality.jitter_ms": (5, 1000),
    "quality.rtt_ms": (20, 5000),
    "voicemail.max_seconds": (10, 600),
    "cdr.retention_days": (1, 36500),
    "recordings.sync_seconds": (0, 3600),
    "monitoring.trunk_check_seconds": (0, 86400),
    "monitoring.phone_offline_minutes": (0, 10080),
    "monitoring.phones_drop_percent": (0, 100),
    "events.retention_days": (1, 3650),
    "disk.check_seconds": (0, 86400),
    "disk.warn_percent": (1, 99),
    "disk.critical_percent": (1, 100),
    "disk.autoclean_percent": (1, 100),
    "disk.autoclean_target_percent": (1, 99),
    "disk.min_keep_days": (0, 3650),
    "archive.sync_seconds": (60, 86400),
    "backup.hour": (0, 23),
    "backup.keep_days": (1, 3650),
    "extensions.default_max_registrations": (1, 50),
    "antifraud.observe_days": (0, 365),
    "provisioning.sip_port": (1, 65535),
    "provisioning.reboot_pause_seconds": (1, 300),
    "network.rtp_start": (1024, 65534),
    "network.rtp_end": (1025, 65535),
    "asterisk.qualify_seconds": (0, 3600),
    "sip.udp_port": (1, 65535),
    "sip.tcp_port": (0, 65535),
    "sip.tls_port": (1, 65535),
    "sip.reg_min": (10, 86400),
    "sip.reg_default": (10, 86400),
    "sip.reg_max": (10, 86400),
    "sip.session_expires": (90, 86400),
    "sip.session_min_se": (90, 3600),
    "calls.max_duration_seconds": (0, 86400),
    "maintenance.trace_max_minutes": (1, 240),
    "update.max_upload_mb": (1, 8192),
    "asterisk.agi_port": (1, 65535),
    "asterisk.ring_timeout": (5, 300),
    "firewall.confirm_seconds": (30, 900),
    "firewall.ssh_port": (1, 65535),
    "firewall.ssh_per_minute": (3, 600),
    "firewall.portal_per_minute": (20, 6000),
    "firewall.ban_minutes": (1, 1440),
}
DSCP = ("cs0", "cs3", "af31", "cs5", "af41", "ef")
WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
CHOICES: dict[str, tuple[str, ...]] = {
    "syslog.protocol": ("udp", "tcp"),
    "antifraud.mode": ("observe", "enforce"),
    "sipguard.mode": ("block", "watch", "off"),
    "ldap.security": ("none", "starttls", "ldaps"),
    "sip.timers": ("no", "yes", "forced"),
    "transfer.callerid_mode": ("original", "transferrer"),
    "sip.send_pai": ("no", "yes"),
    "sip.dscp_signaling": DSCP,
    "sip.dscp_audio": DSCP,
    "archive.mode": ("path", "rsync", "smb", "nfs"),
    "backup.schedule": ("daily", "weekly", "days"),
    "backup.weekday": WEEKDAYS,
    "recordings.format": ("wav",),
    "recordings.internal_mode": ("all", "none", "selected", "except"),
    "recordings.external_mode": ("all", "none", "selected", "except"),
}


class SettingIn(BaseModel):
    value: Any


def _kind(v: Any) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    return type(v).__name__


@router.get("/settings")
def list_settings(ctx: Ctx = Depends(settings_edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(Setting).order_by(Setting.key))
    return [{"key": s.key, "value": s.value, "description": s.description} for s in rows]


class SettingsBatch(BaseModel):
    values: dict[str, Any]


def _validate(key: str, value: Any, current: Any) -> None:
    if _kind(value) != _kind(current):
        raise HTTPException(422, "Тип значения не совпадает с текущим")
    if key in BOUNDS:
        lo, hi = BOUNDS[key]
        if not lo <= value <= hi:
            raise HTTPException(422, f"Допустимо от {lo} до {hi}")
    if key in CHOICES and value not in CHOICES[key]:
        raise HTTPException(422, f"Допустимо: {', '.join(CHOICES[key])}")
    if isinstance(value, list) and not all(isinstance(x, str) for x in value):
        raise HTTPException(422, "В списке допустимы только строки")
    if key == "backup.days" and (not value or any(x not in WEEKDAYS for x in value)):
        raise HTTPException(422, "Дни недели: пн, вт, ср, чт, пт, сб, вс (хотя бы один)")
    if key == "station.timezone":
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError) as e:
            raise HTTPException(422, "Неизвестный часовой пояс (пример: Asia/Yekaterinburg)") from e
    if key in ("network.sip_bind", "network.wan_address") and (value or key == "network.sip_bind"):
        try:
            ipaddress.IPv4Address(value)
        except ValueError as e:
            raise HTTPException(422, "Нужен IPv4-адрес, например 192.168.1.10") from e
    if key == "network.local_nets":
        try:
            for n in value:
                ipaddress.IPv4Network(n, strict=False)
        except ValueError as e:
            raise HTTPException(422, "Сети в формате CIDR, например 192.168.0.0/16") from e
    if key == "ldap.host" and not re.fullmatch(r"[A-Za-z0-9.:\-]{0,253}", value or ""):
        raise HTTPException(422, "Адрес: имя сервера или IP, например dc1.corp.local")
    if (
        key == "onec.url"
        and value.strip()
        and not re.fullmatch(r"https?://[A-Za-z0-9.\-:/_%]{3,300}", value.strip())
    ):
        raise HTTPException(
            422,
            "Адрес OData: http:// или https:// и путь, например https://1c.corp.local/zup/odata/standard.odata",
        )
    if key.startswith("onec.f_") and not re.fullmatch(r"[\w\-. ]{1,64}", str(value or "")):
        raise HTTPException(422, "Поле 1С: буквы, цифры, пробел, дефис и точка")
    if key == "onec.entity" and not re.fullmatch(r"[\w\-.]{1,128}", str(value or "")):
        raise HTTPException(422, "Таблица 1С: например Catalog_Сотрудники")
    if key.startswith("ldap.attr_") and not re.fullmatch(
        r"[A-Za-z][A-Za-z0-9\-]{0,63}", str(value or "")
    ):
        raise HTTPException(422, "Атрибут: латинские буквы, цифры и дефис, например displayName")
    if key == "ldap.filter" and value.strip():
        try:
            parse_filter(value.strip(), None, False, False, None, False)
        except Exception as e:  # noqa: BLE001 — ldap3 бросает разные исключения
            raise HTTPException(
                422, "Фильтр LDAP записан неверно, например (objectClass=person)"
            ) from e
    if key == "sipguard.whitelist":
        try:
            for n in value:
                ipaddress.ip_network(n.strip(), strict=False)
        except ValueError as e:
            raise HTTPException(422, "Адреса или сети в формате CIDR, например 10.0.0.0/8") from e
    if key == "provisioning.allowed_networks":
        try:
            validate_networks(value)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
    if key == "paging.multicast_address" and value:
        try:
            ok = ipaddress.ip_address(value).is_multicast
        except ValueError:
            ok = False
        if not ok:
            raise HTTPException(422, "Адрес multicast: от 224.0.0.0 до 239.255.255.255")
    if (
        key == "provisioning.base_url"
        and value
        and not re.fullmatch(r"http://[A-Za-z0-9_.-]{1,200}(:\d{1,5})?", value)
    ):
        raise HTTPException(422, "Адрес вида http://10.0.0.5:8080 (без пути и пробелов)")
    if key == "provisioning.base_url" and re.search(
        r"//(localhost|127\.\d+\.\d+\.\d+|\[?::1\]?)(:|$)", value or "", re.IGNORECASE
    ):
        raise HTTPException(
            422, "Телефоны не достучатся до localhost: укажите адрес станции в сети"
        )
    if key == "syslog.host" and value and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,253}", value):
        raise HTTPException(422, "Адрес или имя сервера: латиница, цифры и _ . : -")
    if key == "maintenance.sip_trace":
        raise HTTPException(422, "Служебная настройка: включается в разделе «Обслуживание»")
    if key in ("firewall.services", "firewall.enabled", "firewall.last_applied"):
        raise HTTPException(422, "Служебная настройка: правится в разделе «Сетевая защита»")
    if key in ("syslog.state", "health.state"):
        raise HTTPException(422, "Служебная настройка: ведётся станцией сама")
    if key in ("asterisk.gpg_key", "asterisk.gpg_fingerprint"):
        raise HTTPException(422, "Служебная настройка: ключ вносится в «Обслуживание → Asterisk»")
    if key in ("transcribe.state", "transcribe.reload_at"):
        raise HTTPException(422, "Служебная настройка: управляется в разделе «Расшифровки»")
    if key.startswith("wizard."):
        raise HTTPException(422, "Служебная настройка мастера: не правится")
    path = str(value)
    bad_log = not re.fullmatch(r"/[A-Za-z0-9_./-]{1,200}", path) or ".." in path.split("/")
    if key == "maintenance.asterisk_log" and bad_log:
        raise HTTPException(422, "Файл: абсолютный путь из латиницы, цифр и _ . / -")
    if key in (
        "recordings.dir",
        "ivr.sounds_dir",
        "voicemail.dir",
        "transcribe.dir",
        "backup.dir",
        "provisioning.firmware_dir",
    ) and not re.fullmatch(r"/[A-Za-z0-9_./-]{1,200}", value or ""):
        raise HTTPException(422, "Папка: абсолютный путь из латиницы, цифр и _ . / -")
    if key in (
        "recordings.dir",
        "voicemail.dir",
        "transcribe.dir",
        "backup.dir",
        "provisioning.firmware_dir",
    ) and ".." in value.split("/"):
        raise HTTPException(422, "В пути нельзя использовать «..»")
    if key == "disk.db_path" and value:
        if not re.fullmatch(r"/[A-Za-z0-9_./-]{1,200}", value) or ".." in value.split("/"):
            raise HTTPException(422, "Папка: абсолютный путь из латиницы, цифр и _ . / -")
    if key == "archive.path" and value:
        if not re.fullmatch(r"/[A-Za-z0-9_./-]{1,200}", value) or ".." in value.split("/"):
            raise HTTPException(422, "Папка: абсолютный путь из латиницы, цифр и _ . / -")
    if key == "archive.share" and value:
        if not re.fullmatch(r"[A-Za-z0-9_./$-]{1,200}", value) or ".." in value.split("/"):
            raise HTTPException(422, "Допустимы латиница, цифры и _ . / - $, без «..»")
    if key in ("archive.host", "archive.module", "archive.user") and value:
        if not re.fullmatch(r"[A-Za-z0-9_.\\-]{1,128}", value):
            raise HTTPException(422, "Допустимы латиница, цифры и _ . -")
    if key == "station.name" and not (1 <= len(value.strip()) <= 128):
        raise HTTPException(422, "Название станции: от 1 до 128 знаков")


def _apply(ctx: Ctx, values: dict[str, Any]) -> dict[str, Any]:
    rows = {r.key: r for r in ctx.db.scalars(select(Setting).where(Setting.key.in_(list(values))))}
    missing = set(values) - rows.keys()
    if missing:
        raise HTTPException(404, f"Нет такой настройки: {', '.join(sorted(missing))}")
    for key, value in values.items():
        try:
            _validate(key, value, rows[key].value)
        except HTTPException as e:
            if len(values) > 1:
                raise HTTPException(e.status_code, f"{key}: {e.detail}") from e
            raise
    merged = {r.key: r.value for r in ctx.db.scalars(select(Setting))}
    merged.update(values)
    if values.keys() & {"portal.port", "provisioning.http_port"}:
        if merged["portal.port"] == merged["provisioning.http_port"]:
            raise HTTPException(422, "Порт портала и порт HTTP-автонастройки должны различаться")
        from nodus import fw_apply

        changed_ports = any(rows[k].value != values[k] for k in values
                            if k in ("portal.port", "provisioning.http_port"))
        protected = merged.get("firewall.enabled") or fw_apply.read_state().get("enabled")
        if changed_ports and protected:
            raise HTTPException(422, "При включённой сетевой защите порты нельзя менять "
                                "через общие настройки")
    if values.keys() & {"calls.max_concurrent", "calls.pool_regular", "paging.sip_pool"}:
        pools = merged["calls.pool_regular"] + merged["paging.sip_pool"]
        if pools > merged["calls.max_concurrent"]:
            raise HTTPException(
                422,
                f"Пулы ({pools}) больше общего числа звонков ({merged['calls.max_concurrent']})",
            )
    if values.keys() & {"network.rtp_start", "network.rtp_end", "calls.max_concurrent"}:
        lo, hi = merged["network.rtp_start"], merged["network.rtp_end"]
        if lo >= hi:
            raise HTTPException(422, "Начало диапазона RTP должно быть меньше конца")
        if hi - lo + 1 < 2 * merged["calls.max_concurrent"]:
            raise HTTPException(
                422,
                f"В диапазоне RTP {hi - lo + 1} портов, нужно не меньше "
                f"{2 * merged['calls.max_concurrent']} (два порта на разговор)",
            )
    if values.keys() & {k for k in merged if k.startswith("sip.")}:
        if not merged["sip.reg_min"] <= merged["sip.reg_default"] <= merged["sip.reg_max"]:
            raise HTTPException(422, "Сроки регистрации: минимум ≤ по умолчанию ≤ максимум")
        if merged["sip.session_min_se"] > merged["sip.session_expires"]:
            raise HTTPException(422, "Минимальный период обновления сессии больше самого периода")
        if merged["sip.tcp_port"] and merged["sip.tcp_port"] == merged["sip.tls_port"]:
            raise HTTPException(422, "Порты TCP и TLS должны различаться")
    if values.keys() & {k for k in merged if k.startswith("disk.")}:
        if merged["disk.warn_percent"] >= merged["disk.critical_percent"]:
            raise HTTPException(422, "Порог предупреждения должен быть меньше порога ошибки")
        if merged["disk.autoclean_target_percent"] >= merged["disk.autoclean_percent"]:
            raise HTTPException(422, "Цель очистки должна быть меньше порога начала очистки")
    if merged.get("archive.enabled") and values.keys() & {
        k for k in merged if k.startswith("archive.")
    }:
        if merged["archive.mode"] == "path" and not merged["archive.path"]:
            raise HTTPException(422, "Для архива задайте папку")
        if merged["archive.mode"] in ("smb", "nfs") and not (
            merged["archive.host"] and merged["archive.share"]
        ):
            raise HTTPException(422, "Для SMB/NFS задайте адрес сервера и папку (ресурс)")
        if merged["archive.mode"] == "smb" and not merged["archive.user"]:
            raise HTTPException(422, "Для SMB задайте пользователя")
        if merged["archive.mode"] == "rsync" and not (
            merged["archive.host"] and merged["archive.module"] and merged["archive.user"]
        ):
            raise HTTPException(422, "Для rsync задайте адрес, модуль и пользователя")
    for key, value in values.items():
        row = rows[key]
        if row.value == value:
            continue
        write_audit(ctx.db, "setting_changed", user_id=ctx.user.id, object_type="setting",
                    object_id=key, details={"old": row.value, "new": value}, ip=ctx.ip)  # fmt: skip
        row.value = value
        row.updated_by = ctx.user.id
    ctx.db.commit()
    return values


@router.put("/settings/{key}")
def put_setting(key: str, body: SettingIn, ctx: Ctx = Depends(settings_edit)) -> dict[str, Any]:
    _apply(ctx, {key: body.value})
    return {"key": key, "value": body.value}


@router.put("/settings")
def put_settings(body: SettingsBatch, ctx: Ctx = Depends(settings_edit)) -> dict[str, Any]:
    """Несколько настроек разом: либо применяются все, либо ни одна."""
    return {"values": _apply(ctx, body.values)}


@router.get("/audit")
def list_audit(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    action: str | None = None,
    login: str | None = None,
    ctx: Ctx = Depends(audit_view),
) -> dict[str, Any]:
    q = select(AuditLog, User.login).join(User, User.id == AuditLog.user_id, isouter=True)
    if action:
        q = q.where(AuditLog.action == action)
    if login:
        q = q.where(func.lower(User.login) == login.lower())
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery()))
    rows = ctx.db.execute(q.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).all()
    items = [
        {
            "id": a.id,
            "at": a.at.isoformat(),
            "login": who,
            "action": a.action,
            "object_type": a.object_type,
            "object_id": a.object_id,
            "details": a.details,
        }
        for a, who in rows
    ]
    return {"total": total, "items": items}
