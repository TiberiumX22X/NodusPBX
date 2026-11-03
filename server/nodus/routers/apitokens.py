"""Токены API: выпуск, список, отзыв. Управляет ими только человек в сессии (users.manage)."""

from __future__ import annotations

import ipaddress
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from nodus import auth_service as svc
from nodus import clock
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import ApiToken
from nodus.models.apitokens import TOKEN_PERMISSIONS
from nodus.security import new_token, token_hash

router = APIRouter(prefix="/api/api-tokens", tags=["api-tokens"])
manage = require_permission("users.manage")
MAX_DAYS = 3650


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    permissions: list[str] = Field(min_length=1)
    networks: list[str] = Field(default_factory=list, max_length=20)
    days: int | None = Field(default=None, ge=1, le=MAX_DAYS)  # None — бессрочный


def _view(t: ApiToken) -> dict[str, Any]:
    iso = lambda d: d.isoformat() if isinstance(d, datetime) else None  # noqa: E731
    return {
        "id": t.id, "name": t.name, "prefix": t.prefix, "permissions": t.permissions,
        "networks": t.networks, "expires_at": iso(t.expires_at),
        "last_used_at": iso(t.last_used_at),
        "last_used_ip": t.last_used_ip, "revoked": t.revoked_at is not None,
        "expired": bool(t.expires_at and t.expires_at <= clock.utcnow()),
    }  # fmt: skip


@router.get("")
def items(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    rows = ctx.db.scalars(select(ApiToken).order_by(ApiToken.id.desc())).all()
    return {"items": [_view(t) for t in rows], "allowed_permissions": list(TOKEN_PERMISSIONS)}


@router.post("", status_code=201)
def create(body: TokenIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if ctx.token is not None:
        raise HTTPException(403, "Токеном нельзя выпускать токены")
    bad = [p for p in body.permissions if p not in TOKEN_PERMISSIONS]
    if bad:
        raise HTTPException(422, f"Токену нельзя выдать права: {', '.join(bad)}")
    mine = set(svc.permission_codes(ctx.db, ctx.user))
    if not set(body.permissions) <= mine:
        raise HTTPException(422, "Нельзя выдать токену права, которых нет у вас")
    nets: list[str] = []
    for n in body.networks:
        try:
            nets.append(str(ipaddress.ip_network(n.strip(), strict=False)))
        except ValueError as e:
            raise HTTPException(422, f"Неверная сеть: {n}") from e
    raw = "nodus_" + new_token()
    t = ApiToken(
        name=body.name.strip(), prefix=raw[:12], token_hash=token_hash(raw),
        permissions=sorted(set(body.permissions)), networks=nets, owner_id=ctx.user.id,
        expires_at=clock.utcnow() + timedelta(days=body.days) if body.days else None,
    )  # fmt: skip
    ctx.db.add(t)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Токен с таким именем уже есть") from e
    write_audit(ctx.db, "api_token_created", user_id=ctx.user.id, object_type="api_token",
                object_id=t.id, details={"name": t.name, "permissions": t.permissions,
                "networks": nets, "days": body.days}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {**_view(t), "token": raw}  # показывается один раз


@router.delete("/{tid}")
def revoke(tid: int, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    t = ctx.db.get(ApiToken, tid)
    if t is None:
        raise HTTPException(404, "Токен не найден")
    if t.revoked_at is None:
        t.revoked_at = clock.utcnow()
        t.updated_by = ctx.user.id
    write_audit(ctx.db, "api_token_revoked", user_id=ctx.user.id, object_type="api_token",
                object_id=t.id, details={"name": t.name}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(t)
