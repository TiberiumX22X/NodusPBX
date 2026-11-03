"""Мастер первоначальной настройки. До создания администратора доступ — по ключу установки."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session as DbSession

from nodus import apply_service as ap
from nodus import wizard_service as ws
from nodus.audit import write_audit
from nodus.deps import Ctx, client_ip, get_db
from nodus.routers import admin, extensions, numbering

router = APIRouter(prefix="/api/setup", tags=["setup"])


def _err(e: ws.SetupError) -> HTTPException:
    return HTTPException(e.status, e.message)


def setup_ctx(
    request: Request,
    db: DbSession = Depends(get_db),
    x_setup_token: str | None = Header(None),
) -> Ctx:
    if not ws.is_open(db):
        raise HTTPException(410, "Первоначальная настройка уже завершена")
    ip = client_ip(request)
    try:
        ws.check_code(db, x_setup_token, ip)
    except ws.SetupError as e:
        raise _err(e) from e
    # пользователя ещё нет: правки идут в аудит без автора, с пометкой setup
    return Ctx(db, None, SimpleNamespace(id=None), ip)  # type: ignore[arg-type]


@router.get("/status")
def status(db: DbSession = Depends(get_db)) -> dict[str, bool]:
    """Открыт ли мастер: страница входа решает, что показывать. Больше ничего не раскрывается."""
    return {"open": ws.is_open(db)}


@router.post("/check", status_code=204)
def check(ctx: Ctx = Depends(setup_ctx)) -> None:
    return None


@router.get("/state")
def state(ctx: Ctx = Depends(setup_ctx)) -> dict[str, Any]:
    return {
        "detect": ws.detect(ctx.db),
        "values": ws.current(ctx.db),
        "ranges": ws.ranges(ctx.db),
    }


class SettingsIn(BaseModel):
    values: dict[str, Any]


@router.put("/settings")
def put_settings(body: SettingsIn, ctx: Ctx = Depends(setup_ctx)) -> dict[str, Any]:
    bad = set(body.values) - ws.KEYS
    if bad:
        raise HTTPException(422, f"Эту настройку мастер не меняет: {', '.join(sorted(bad))}")
    admin._apply(ctx, body.values)
    return {"values": ws.current(ctx.db)}


@router.post("/ranges", status_code=201)
def add_range(body: numbering.RangeIn, ctx: Ctx = Depends(setup_ctx)) -> dict[str, Any]:
    return numbering.create_range(body, ctx)


@router.delete("/ranges/{rid}")
def drop_range(rid: int, ctx: Ctx = Depends(setup_ctx)) -> dict[str, str]:
    return numbering.delete_range(rid, ctx)


class BatchIn(BaseModel):
    start: str
    count: int
    name_template: str = "{n}"


@router.post("/extensions/preview")
def preview(body: BatchIn, ctx: Ctx = Depends(setup_ctx)) -> dict[str, Any]:
    try:
        numbers, free = ws.plan_numbers(ctx.db, body.start.strip(), body.count)
        ws.name_for(body.name_template, body.start)
    except ws.SetupError as e:
        raise _err(e) from e
    return {
        "numbers": numbers[:20],
        "will_create": len(numbers),
        "free": free,
        "last": numbers[-1] if numbers else None,
    }


@router.post("/extensions", status_code=201)
def create_batch(body: BatchIn, ctx: Ctx = Depends(setup_ctx)) -> dict[str, Any]:
    try:
        numbers, free = ws.plan_numbers(ctx.db, body.start.strip(), body.count)
        if len(numbers) < body.count:
            raise ws.SetupError(
                422,
                f"Свободно только {free} номеров от {body.start}: "
                "расширьте диапазоны или уменьшите количество",
            )
        for n in numbers:
            extensions.create_row(
                ctx, extensions.ExtensionIn(number=n, name=ws.name_for(body.name_template, n))
            )
    except ws.SetupError as e:
        ctx.db.rollback()
        raise _err(e) from e
    except HTTPException:
        ctx.db.rollback()
        raise
    write_audit(
        ctx.db,
        "wizard_extensions_created",
        details={"first": numbers[0], "last": numbers[-1], "count": len(numbers), "setup": True},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"created": len(numbers), "first": numbers[0], "last": numbers[-1]}


class FinishIn(BaseModel):
    login: str
    full_name: str | None = None
    password: str


@router.post("/finish", status_code=201)
def finish(body: FinishIn, ctx: Ctx = Depends(setup_ctx)) -> dict[str, str]:
    try:
        user = ws.finish(ctx.db, body.login, body.full_name, body.password, ctx.ip)
    except ws.SetupError as e:
        raise _err(e) from e
    # сеть применяется сама: на свежей станции звонков нет, перезапуск безопасен
    try:
        ap.request(ctx.db)
        applied = "requested"
    except ap.ApplyError:
        applied = "unavailable"
    return {"login": user.login, "apply": applied}
