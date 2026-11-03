"""Память и открытые файлы служб станции: текущие значения и график за сутки."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from nodus import resource_service as rs
from nodus.deps import Ctx, require_permission

router = APIRouter(prefix="/api/resources", tags=["resources"])
view = require_permission("reports.view")


@router.get("")
def resources(hours: int = Query(24, ge=1, le=336), ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return {"services": rs.report(ctx.db, hours)}
