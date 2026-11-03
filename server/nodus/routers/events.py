"""Центр событий: журнал предупреждений и каналы уведомлений."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from nodus import clock, events_service, health_service, notify_service
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any, require_permission
from nodus.models import Event, NotificationChannel
from nodus.security import encrypt

router = APIRouter(prefix="/api/events", tags=["events"])
channels_router = APIRouter(prefix="/api/notification-channels", tags=["events"])
view = require_permission("audit.view")
edit = require_permission("settings.edit")
view_health = require_any("audit.view", "health.view")


def _view(e: Event) -> dict[str, Any]:
    return {
        "id": e.id, "at": e.at.isoformat(), "last_at": e.last_at.isoformat(),
        "level": e.level, "source": e.source, "code": e.code, "title": e.title,
        "details": e.details, "node": e.node, "count": e.count,
        "acknowledged": e.acknowledged_at is not None,
        "resolved": e.resolved_at is not None,
        "notified": e.notified_at is not None,
    }  # fmt: skip


@router.get("")
def items(
    status: Literal["open", "all", "resolved"] = "open",
    level: str | None = None,
    source: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    ctx: Ctx = Depends(view),
) -> dict[str, Any]:
    q = select(Event)
    if status == "open":
        q = q.where(Event.resolved_at.is_(None))
    elif status == "resolved":
        q = q.where(Event.resolved_at.is_not(None))
    if level:
        q = q.where(Event.level == level)
    if source:
        q = q.where(Event.source == source)
    total = ctx.db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = ctx.db.scalars(q.order_by(Event.last_at.desc(), Event.id.desc()).limit(limit)
                          .offset(offset)).all()  # fmt: skip
    return {"total": total, "items": [_view(e) for e in rows]}


@router.get("/summary")
def summary(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    rows = ctx.db.execute(
        select(Event.level, func.count()).where(Event.resolved_at.is_(None),
                                                Event.acknowledged_at.is_(None))
        .group_by(Event.level)
    ).all()  # fmt: skip
    by = {lv: n for lv, n in rows}
    return {"open": sum(by.values()), "error": by.get("error", 0),
            "warning": by.get("warning", 0), "info": by.get("info", 0)}  # fmt: skip


@router.get("/overview")
def overview(ctx: Ctx = Depends(view_health)) -> dict[str, Any]:
    """Светофор состояния станции: службы, копия, диск, сертификат, защита, время, кластер.
    Для Zabbix: токен API с правом health.view; score 0 — всё хорошо, 2 — предупреждение,
    3 — авария."""
    out = health_service.overview(ctx.db)
    out["score"] = health_service.LEVEL_RANK.get(out["level"], 0)
    return out


def _event_or_404(ctx: Ctx, event_id: int) -> Event:
    e = ctx.db.get(Event, event_id)
    if e is None:
        raise HTTPException(404, "Событие не найдено")
    return e


@router.post("/{event_id}/ack")
def ack(event_id: int, ctx: Ctx = Depends(view)) -> dict[str, Any]:
    e = _event_or_404(ctx, event_id)
    events_service.acknowledge(ctx.db, e.id, ctx.user.id)
    write_audit(ctx.db, "event_acknowledged", user_id=ctx.user.id, object_type="event",
                object_id=e.id, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(e)


@router.post("/{event_id}/resolve")
def close(event_id: int, ctx: Ctx = Depends(view)) -> dict[str, Any]:
    e = _event_or_404(ctx, event_id)
    if e.resolved_at is None:
        e.resolved_at = clock.utcnow()
    write_audit(ctx.db, "event_resolved", user_id=ctx.user.id, object_type="event",
                object_id=e.id, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(e)


# ---- каналы ---------------------------------------------------------------------------------


class ChannelIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    kind: Literal["email", "webhook"]
    enabled: bool = True
    min_level: Literal["info", "warning", "error"] = "warning"
    config: dict[str, Any]
    secret: str | None = Field(
        default=None, max_length=500
    )  # пустая строка — убрать, None — не менять


def _channel_view(c: NotificationChannel) -> dict[str, Any]:
    return {
        "id": c.id, "name": c.name, "kind": c.kind, "enabled": c.enabled,
        "min_level": c.min_level, "config": c.config, "has_secret": bool(c.secret_encrypted),
        "last_ok_at": c.last_ok_at.isoformat() if c.last_ok_at else None,
        "last_error": c.last_error,
    }  # fmt: skip


def _channel_or_404(ctx: Ctx, cid: int) -> NotificationChannel:
    c = ctx.db.get(NotificationChannel, cid)
    if c is None:
        raise HTTPException(404, "Канал не найден")
    return c


def _apply(ctx: Ctx, c: NotificationChannel, body: ChannelIn) -> None:
    try:
        c.config = notify_service.validate_config(body.kind, body.config)
    except (notify_service.ChannelError, ValueError, TypeError) as e:
        raise HTTPException(422, str(e)) from e
    c.name, c.kind, c.enabled, c.min_level = (
        body.name.strip(),
        body.kind,
        body.enabled,
        body.min_level,
    )
    if body.secret is not None:
        c.secret_encrypted = encrypt(body.secret) if body.secret else None


@channels_router.get("")
def channels(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    rows = ctx.db.scalars(select(NotificationChannel).order_by(NotificationChannel.name)).all()
    return {"items": [_channel_view(c) for c in rows]}


@channels_router.post("", status_code=201)
def create_channel(body: ChannelIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    c = NotificationChannel(name="", kind=body.kind, config={})
    _apply(ctx, c, body)
    ctx.db.add(c)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Канал с таким именем уже есть") from e
    write_audit(ctx.db, "channel_created", user_id=ctx.user.id, object_type="channel",
                object_id=c.id, details={"name": c.name, "kind": c.kind}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _channel_view(c)


@channels_router.put("/{cid}")
def update_channel(cid: int, body: ChannelIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    c = _channel_or_404(ctx, cid)
    _apply(ctx, c, body)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Канал с таким именем уже есть") from e
    write_audit(ctx.db, "channel_updated", user_id=ctx.user.id, object_type="channel",
                object_id=c.id, details={"name": c.name}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _channel_view(c)


@channels_router.delete("/{cid}", status_code=204)
def delete_channel(cid: int, ctx: Ctx = Depends(edit)) -> None:
    c = _channel_or_404(ctx, cid)
    write_audit(ctx.db, "channel_deleted", user_id=ctx.user.id, object_type="channel",
                object_id=c.id, details={"name": c.name}, ip=ctx.ip)  # fmt: skip
    ctx.db.delete(c)
    ctx.db.commit()


@channels_router.post("/{cid}/test")
def test_channel(cid: int, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    c = _channel_or_404(ctx, cid)
    try:
        notify_service.send_test(ctx.db, c)
        c.last_ok_at, c.last_error = clock.utcnow(), None
        ok, err = True, None
    except Exception as e:  # noqa: BLE001
        ok, err = False, f"{type(e).__name__}: {e}"[:300]
        c.last_error = err
    write_audit(ctx.db, "channel_tested", user_id=ctx.user.id, object_type="channel",
                object_id=c.id, details={"ok": ok}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"ok": ok, "error": err}
