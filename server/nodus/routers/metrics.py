"""Выгрузка состояния для Prometheus и Zabbix."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from nodus import clock
from nodus import metrics_service as ms
from nodus import quality_service as qs
from nodus.deps import Ctx, require_permission
from nodus.stationtime import station_tz

router = APIRouter(tags=["monitoring"])
view = require_permission("reports.view")


@router.get("/api/metrics", response_class=PlainTextResponse)
def prometheus(ctx: Ctx = Depends(view)) -> PlainTextResponse:
    return PlainTextResponse(ms.prometheus(ms.collect(ctx.db)),
                             media_type="text/plain; version=0.0.4; charset=utf-8")  # fmt: skip


@router.get("/api/metrics.json")
def zabbix(ctx: Ctx = Depends(view)) -> dict[str, float]:
    return ms.flat(ms.collect(ctx.db))


@router.get("/api/quality")
def quality(
    date_from: date | None = None, date_to: date | None = None, ctx: Ctx = Depends(view)
) -> dict[str, Any]:
    tz = station_tz(ctx.db)
    d_to = date_to or clock.utcnow().astimezone(tz).date()
    d_from = date_from or d_to - timedelta(days=6)
    if d_from > d_to:
        raise HTTPException(422, "Дата «С» позже даты «По»")
    if (d_to - d_from).days > 366:
        raise HTTPException(422, "Период не больше года")
    return qs.report(ctx.db, d_from, d_to)
