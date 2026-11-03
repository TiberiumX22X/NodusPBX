"""Защита SIP от подбора пароля: список блокировок, ручная блокировка и снятие."""

from __future__ import annotations

import ipaddress
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from nodus import sipguard_service as sg
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission

router = APIRouter(prefix="/api/sipguard", tags=["sipguard"])
view = require_permission("antifraud.view")
manage = require_permission("antifraud.manage")


def _view(b: Any) -> dict[str, Any]:
    return {"id": b.id, "ip": b.ip, "reason": b.reason, "source": b.source,
            "failures": b.failures, "account": b.last_account,
            "created_at": b.created_at.isoformat(),
            "until": b.until.isoformat() if b.until else None}  # fmt: skip


@router.get("/bans")
def bans(ctx: Ctx = Depends(view)) -> list[dict[str, Any]]:
    return [_view(b) for b in sg.active_bans(ctx.db)]


class BanIn(BaseModel):
    ip: str
    minutes: int = Field(60, ge=0, le=525600)


@router.post("/bans", status_code=201)
def add(body: BanIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        ip = str(ipaddress.ip_address(body.ip.strip()))
    except ValueError as e:
        raise HTTPException(422, "Нужен один IP-адрес, например 203.0.113.5") from e
    if sg.protected(ctx.db, ip):
        raise HTTPException(409, "Адрес из локальной сети станции или белого списка не блокируется")
    row = sg.ban(ctx.db, ip, source="manual", reason=f"заблокирован вручную: {ctx.user.login}",
                 minutes=body.minutes)  # fmt: skip
    if row is None:
        raise HTTPException(409, "Адрес уже заблокирован")
    write_audit(ctx.db, "sip_ban_added", user_id=ctx.user.id, object_type="sip_ban",
                object_id=row.id, details={"ip": ip, "minutes": body.minutes},
                ip=ctx.ip)  # fmt: skip
    sg.write_acl(ctx.db)
    ctx.db.commit()
    return _view(row)


@router.delete("/bans/{ban_id}")
def remove(ban_id: int, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    ip = sg.unban(ctx.db, ban_id)
    if ip is None:
        raise HTTPException(404, "Блокировка не найдена")
    write_audit(ctx.db, "sip_ban_removed", user_id=ctx.user.id, object_type="sip_ban",
                object_id=ban_id, details={"ip": ip}, ip=ctx.ip)  # fmt: skip
    sg.write_acl(ctx.db)
    ctx.db.commit()
    return {"status": "deleted"}
