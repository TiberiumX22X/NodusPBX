"""Настройки ОС из портала: сеть (с автооткатом), имя хоста, часовой пояс, серверы времени."""

from __future__ import annotations

import ipaddress
import json
import time
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from nodus import apply_service as ap
from nodus import os_service as osv
from nodus import station
from nodus import vip_apply as vip
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Setting
from nodus.os_apply import OsError
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/os", tags=["os"])
manage = require_permission("nodes.manage")


class NetworkIn(BaseModel):
    interface: str = Field(min_length=1, max_length=15)
    address: str
    prefix: int = Field(ge=8, le=30)
    gateway: str
    dns: list[str] = Field(default_factory=list, max_length=3)
    confirm: bool = False


class SystemIn(BaseModel):
    timezone: str | None = None
    hostname: str | None = None
    ntp_servers: list[str] | None = Field(default=None, max_length=4)


class VipIn(BaseModel):
    interface: str
    address: str
    prefix: int = Field(ge=8, le=30)


class VipActionIn(BaseModel):
    confirm: bool = False


def _vip_state() -> dict[str, Any]:
    # Тот же root-owned каталог, который уже используется для статуса помощника.
    try:
        d = json.loads((ap.state_file().parent / "vip.json").read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            return {}
    except (OSError, ValueError):
        return {}
    ch = d.get("change") or {}
    if ch.get("state") == "pending":
        ch["seconds_left"] = max(0, int(ch.get("deadline", 0)) - int(time.time()))
    return d


def _vip_blocked() -> bool:
    d = _vip_state()
    return bool(d.get("active") or (d.get("change") or {}).get("state") == "pending")


def _submit(action: str, **fields: Any) -> None:
    try:
        ap.submit(action, **fields)
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e


@router.get("")
def state(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    d = osv.snapshot()
    d["ha"] = station.ha_status() is not None
    d["rollback_seconds"] = get_setting(ctx.db, "os.rollback_seconds")
    d["sip_bind"] = get_setting(ctx.db, "network.sip_bind")
    d["vip"] = _vip_state()
    return d


@router.get("/change")
def change(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Лёгкий запрос для полосы подтверждения (опрашивается со всех страниц)."""
    return {"change": osv.netchange(), "job": ap.job()}


@router.post("/network", status_code=202)
def network(body: NetworkIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if _vip_blocked():
        raise HTTPException(409, "Сначала выключите общий IP и подтвердите изменение, "
                                 "затем меняйте основную сеть")
    if station.ha_status() is not None:
        raise HTTPException(
            409, "Станция работает в паре: адрес узла записан в настройках пары. "
                 "Меняйте его через пересоздание пары (раздел «Узлы»)")  # fmt: skip
    ch = osv.netchange()
    if ch and ch.get("state") == "pending":
        raise HTTPException(409, "Предыдущее изменение сети ещё не подтверждено")
    try:
        addr = ipaddress.IPv4Address(body.address)
        net = ipaddress.IPv4Network(f"{addr}/{body.prefix}", strict=False)
        gw = ipaddress.IPv4Address(body.gateway)
        for x in body.dns:
            ipaddress.IPv4Address(x)
    except ValueError as e:
        raise HTTPException(422, "Адрес, шлюз и DNS — IPv4-адреса вида 192.168.1.10") from e
    if gw not in net or gw == addr or addr in (net.network_address, net.broadcast_address):
        raise HTTPException(422, "Шлюз должен быть в той же сети, что и адрес, и не равен ему")
    if addr.is_loopback or addr.is_multicast or addr.is_unspecified:
        raise HTTPException(422, "Недопустимый адрес")
    names = {i["name"] for i in osv.interfaces()}
    if names and body.interface not in names:
        raise HTTPException(422, "Такого сетевого интерфейса нет")
    cur = next((i for i in osv.interfaces() if i["name"] == body.interface), None)
    cur_addrs = {a["address"] for a in (cur or {}).get("addresses", [])}
    if str(addr) not in cur_addrs and not body.confirm:
        raise HTTPException(
            409, "Адрес изменится: после применения откройте портал по новому адресу и "
                 "нажмите «Всё работает». Если не подтвердить, сеть вернётся сама. "
                 "Повторите с подтверждением")  # fmt: skip
    wait = int(get_setting(ctx.db, "os.rollback_seconds"))
    osv.write_params({"interface": body.interface, "address": str(addr), "prefix": body.prefix,
                      "gateway": str(gw), "dns": body.dns, "wait": wait})  # fmt: skip
    _submit("os-network")
    write_audit(ctx.db, "os_network_started", user_id=ctx.user.id, object_type="os",
                details={"interface": body.interface, "address": str(addr), "gateway": str(gw)},
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/vip", status_code=202)
def vip_save(body: VipIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if station.ha_status() is not None or _vip_blocked():
        raise HTTPException(409, "Параметры общего IP меняются только вне HA "
                                 "и при выключенном адресе")
    try:
        params = vip.validate(body.model_dump())
    except (ValueError, OsError) as e:
        raise HTTPException(422, str(e)) from e
    if body.interface not in {i["name"] for i in osv.interfaces()}:
        raise HTTPException(422, "Такого сетевого интерфейса нет")
    _submit("vip-save", vip=params)
    write_audit(ctx.db, "vip_save_started", user_id=ctx.user.id, object_type="os",
                details=params, ip=ctx.ip)
    ctx.db.commit()
    return ap.job()


@router.post("/vip/{action}", status_code=202)
def vip_action(action: str, body: VipActionIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if action not in ("activate", "deactivate", "confirm", "revert"):
        raise HTTPException(404, "Неизвестное действие общего IP")
    fields: dict[str, Any] = {}
    if action in ("activate", "deactivate"):
        if station.ha_status() is not None:
            raise HTTPException(409, "Общий IP пары управляется в разделе «Узлы»")
        if not body.confirm:
            raise HTTPException(409, "Подтвердите, что адрес освобождён на всех узлах прежней АТС")
        if (osv.netchange() or {}).get("state") == "pending":
            raise HTTPException(409, "Сначала подтвердите изменение основной сети")
        fields["vip"] = {"confirm": True,
                         "wait": int(get_setting(ctx.db, "os.rollback_seconds"))}
    _submit(f"vip-{action}", **fields)
    write_audit(ctx.db, f"vip_{action}_started", user_id=ctx.user.id, object_type="os", ip=ctx.ip)
    ctx.db.commit()
    return ap.job()


@router.post("/system", status_code=202)
def system(body: SystemIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if body.timezone:
        try:
            ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError, ValueError, OSError) as e:
            raise HTTPException(422, "Неизвестный часовой пояс (пример: Asia/Yekaterinburg)") from e
        params["timezone"] = body.timezone
    if body.hostname:
        if not osv.HOSTNAME.fullmatch(body.hostname):
            raise HTTPException(
                422, "Имя хоста: строчные латинские буквы и цифры, дефис внутри, до 63 знаков"
            )
        params["hostname"] = body.hostname
    if body.ntp_servers is not None:
        for s in body.ntp_servers:
            if not s or len(s) > 253 or not all(c.isalnum() or c in ".-" for c in s):
                raise HTTPException(422, f"Сервер времени «{s}» записан неверно")
        params["ntp_servers"] = body.ntp_servers
    if not params:
        raise HTTPException(422, "Нечего менять")
    osv.write_params(params)
    _submit("os-system")
    if "timezone" in params:
        row = ctx.db.execute(select(Setting).where(Setting.key == "station.timezone")).scalar()
        if row is not None:
            row.value = params["timezone"]
    write_audit(ctx.db, "os_system_started", user_id=ctx.user.id, object_type="os",
                details=params, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/confirm")
def confirm(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ch = osv.netchange()
    if not ch or ch.get("state") != "pending":
        raise HTTPException(409, "Нет сетевого изменения, ожидающего подтверждения")
    new = (ch.get("new") or {}).get("address")
    old = ch.get("old_address")
    # адрес SIP, равный прежнему адресу станции, следует за новым (применяется кнопкой «Применить»)
    row = ctx.db.execute(select(Setting).where(Setting.key == "network.sip_bind")).scalar()
    moved = bool(row is not None and old and new and row.value == old)
    if moved:
        row.value = new
    _submit("os-confirm")
    write_audit(ctx.db, "os_network_confirmed", user_id=ctx.user.id, object_type="os",
                details={"sip_bind_moved": moved}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/revert")
def revert(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ch = osv.netchange()
    if not ch or ch.get("state") != "pending":
        raise HTTPException(409, "Нет сетевого изменения для отката")
    _submit("os-revert")
    write_audit(ctx.db, "os_network_reverted", user_id=ctx.user.id, object_type="os", ip=ctx.ip)
    ctx.db.commit()
    return ap.job()
