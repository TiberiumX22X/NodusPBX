"""Панель диспетчера: табло, вызовы выбранного номера, справочник, перевод и перехват."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from nodus import dispatch_service as ds
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import DispatchFavorite, Extension

router = APIRouter(prefix="/api/dispatch", tags=["dispatch"])
use = require_permission("dispatcher.use")


@router.get("/state")
def state(ext: str = Query(""), ctx: Ctx = Depends(use)) -> dict[str, Any]:
    from nodus import dispatch_live
    from nodus import wallboard_service as board_service

    rows = dispatch_live.snapshot(ds.ami_factory)
    if rows is not None:
        result = dispatch_live.state(ctx.db, ext, rows)
    else:
        result = {"board": ds.board(ctx.db), "calls": ds.my_calls(ctx.db, ext) if ext else [],
                  "live": False}
    connections = board_service.conversations(rows or [], result["board"])
    board_service.enrich(result["board"], connections, board_service.usage(ctx.db))
    result.update(connections=connections, usage_period_days=board_service.PERIOD_DAYS)
    return result


@router.get("/directory")
def directory(q: str = Query("", max_length=100), ctx: Ctx = Depends(use)) -> list[dict[str, Any]]:
    from nodus import dispatch_live

    rows = dispatch_live.snapshot(ds.ami_factory)
    states = None if rows is None else {
        b["number"]: b for b in dispatch_live.state(ctx.db, "", rows)["board"]
    }
    return ds.directory_search(ctx.db, q, states)


class TransferIn(BaseModel):
    ext: str
    target: str
    channel: str = Field(default="", max_length=200)


@router.post("/transfer")
def transfer(body: TransferIn, ctx: Ctx = Depends(use)) -> dict[str, str]:
    try:
        target = ds.transfer(ctx.db, body.ext, body.target, body.channel)
    except ds.DispatchError as e:
        raise HTTPException(e.status, str(e)) from e
    details = {"ext": body.ext, "target": target}
    write_audit(ctx.db, "dispatch_transfer", user_id=ctx.user.id, object_type="extension",
                object_id=None, details=details, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "ok", "message": f"Вызов переведён на {target}"}


class PickupIn(BaseModel):
    ext: str
    target: str


@router.post("/pickup")
def pickup(body: PickupIn, ctx: Ctx = Depends(use)) -> dict[str, str]:
    try:
        ds.pickup(ctx.db, body.ext, body.target)
    except ds.DispatchError as e:
        raise HTTPException(e.status, str(e)) from e
    details = {"ext": body.ext, "target": body.target}
    write_audit(ctx.db, "dispatch_pickup", user_id=ctx.user.id, object_type="extension",
                object_id=None, details=details, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    msg = "Ваш телефон сейчас зазвонит: ответьте, чтобы принять вызов"
    return {"status": "calling", "message": msg}


MAX_FAVORITES = 200


@router.get("/favorites")
def favorites(ctx: Ctx = Depends(use)) -> list[str]:
    """Избранные добавочные текущего пользователя (у каждого диспетчера свои)."""
    rows = ctx.db.scalars(
        select(DispatchFavorite.number)
        .where(DispatchFavorite.user_id == ctx.user.id)
        .order_by(DispatchFavorite.number)
    )
    return list(rows)


@router.put("/favorites/{number}")
def add_favorite(number: str, ctx: Ctx = Depends(use)) -> dict[str, str]:
    ext = ctx.db.scalar(
        select(Extension.id).where(Extension.number == number, Extension.is_deleted.is_(False))
    )
    if ext is None:
        raise HTTPException(404, "Такого добавочного нет")
    have = ctx.db.scalars(
        select(DispatchFavorite.number).where(DispatchFavorite.user_id == ctx.user.id)
    ).all()
    if number not in have:
        if len(have) >= MAX_FAVORITES:
            raise HTTPException(409, f"В избранном не больше {MAX_FAVORITES} номеров")
        ctx.db.add(DispatchFavorite(user_id=ctx.user.id, number=number))
        ctx.db.commit()
    return {"status": "ok"}


@router.delete("/favorites/{number}")
def remove_favorite(number: str, ctx: Ctx = Depends(use)) -> dict[str, str]:
    ctx.db.execute(
        delete(DispatchFavorite).where(
            DispatchFavorite.user_id == ctx.user.id, DispatchFavorite.number == number
        )
    )
    ctx.db.commit()
    return {"status": "ok"}
