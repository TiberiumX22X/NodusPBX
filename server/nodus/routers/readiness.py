"""Обзор готовности: только чтение, без действий root-helper и тестовых вызовов."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from nodus import readiness_service
from nodus.deps import Ctx, require_permission, resolve

router = APIRouter(prefix="/api/readiness", tags=["readiness"])
manage = require_permission("nodes.manage")


@router.get("")
def report(
    request: Request,
    caller: str | None = Query(None, pattern=r"^[0-9]{1,32}$"),
    dialled: str | None = Query(None, pattern=r"^[0-9]{1,32}$"),
    ctx: Ctx = Depends(manage),
) -> dict[str, Any]:
    if (caller is None) != (dialled is None):
        raise HTTPException(422, "Укажите звонящего и набираемый номер вместе")
    _, permissions = resolve(request, ctx.db)
    return readiness_service.report(ctx.db, permissions, caller=caller, dialled=dialled)
