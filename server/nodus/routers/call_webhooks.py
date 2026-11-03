"""Webhook событий звонков: получатели, проверка отправкой."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from nodus import clock
from nodus import webhook_service as ws
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import CallWebhook, Cdr
from nodus.security import encrypt

router = APIRouter(prefix="/api/call-webhooks", tags=["call-webhooks"])
edit = require_permission("settings.edit")


class HookIn(BaseModel):
    name: str
    url: str
    secret: str | None = None  # пусто — оставить прежний; "-" — убрать
    events: list[str]
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v

    @field_validator("events")
    @classmethod
    def _events(cls, v: list[str]) -> list[str]:
        if not v or any(e not in ws.EVENTS for e in v):
            raise ValueError("События: начало, ответ, конец (started, answered, ended)")
        return sorted(set(v), key=list(ws.EVENTS).index)


def _view(h: CallWebhook) -> dict[str, Any]:
    return {"id": h.id, "name": h.name, "url": h.url, "events": h.events, "enabled": h.enabled,
            "has_secret": bool(h.secret_encrypted),
            "last_ok_at": h.last_ok_at.isoformat() if h.last_ok_at else None,
            "last_error": h.last_error}  # fmt: skip


def _get(ctx: Ctx, hid: int) -> CallWebhook:
    h = ctx.db.get(CallWebhook, hid)
    if h is None:
        raise HTTPException(404, "Получатель не найден")
    return h


def _fill(h: CallWebhook, body: HookIn) -> None:
    try:
        h.url = ws.validate_url(body.url)
    except ws.HookError as e:
        raise HTTPException(422, str(e)) from e
    h.name, h.events, h.enabled = body.name, body.events, body.enabled
    if body.secret == "-":  # noqa: S105
        h.secret_encrypted = None
    elif body.secret:
        h.secret_encrypted = encrypt(body.secret)


def _save(ctx: Ctx, h: CallWebhook, action: str) -> dict[str, Any]:
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Получатель с таким названием уже есть") from e
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type="call_webhook", object_id=h.id,
                details={"name": h.name, "events": h.events}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(h)


@router.get("")
def items(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [_view(h) for h in ctx.db.scalars(select(CallWebhook).order_by(CallWebhook.name))]


@router.post("", status_code=201)
def create(body: HookIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    h = CallWebhook()
    _fill(h, body)
    ctx.db.add(h)
    return _save(ctx, h, "call_webhook_created")


@router.put("/{hid}")
def update(hid: int, body: HookIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    h = _get(ctx, hid)
    _fill(h, body)
    return _save(ctx, h, "call_webhook_changed")


@router.delete("/{hid}")
def remove(hid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    h = _get(ctx, hid)
    write_audit(ctx.db, "call_webhook_deleted", user_id=ctx.user.id, object_type="call_webhook",
                object_id=h.id, details={"name": h.name}, ip=ctx.ip)  # fmt: skip
    ctx.db.delete(h)
    ctx.db.commit()
    return {"status": "deleted"}


@router.post("/{hid}/test")
def test(hid: int, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Отправить пробное событие сразу, не дожидаясь звонка."""
    h = _get(ctx, hid)
    sample = Cdr(id=0, uniqueid="test", direction="internal", caller="1001",
                 caller_name="Проверка", callee="1002", started_at=clock.utcnow(),
                 disposition="answered", duration_seconds=0, billsec=0)  # fmt: skip
    body = ws.payload(ctx.db, "ended", sample, test=True)
    try:
        ws.send_one(h, "ended", body)
        h.last_ok_at, h.last_error = clock.utcnow(), None
        res = {"ok": True, "error": None}
    except Exception as e:  # noqa: BLE001
        h.last_error = f"{type(e).__name__}: {e}"[:300]
        res = {"ok": False, "error": h.last_error}
    ctx.db.commit()
    return res
