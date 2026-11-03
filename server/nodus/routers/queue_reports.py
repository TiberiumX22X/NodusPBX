"""Отчёты по очередям и уровню сервиса."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from nodus import clock
from nodus import queue_report_service as qrs
from nodus import report_service as rs
from nodus.deps import Ctx, require_permission
from nodus.stationtime import station_tz

router = APIRouter(prefix="/api/queue-reports", tags=["queue-reports"])
view = require_permission("reports.view")


@router.get("")
def get_report(
    date_from: date | None = None,
    date_to: date | None = None,
    queue_id: int | None = None,
    format: str = Query("json", pattern="^(json|csv)$"),
    ctx: Ctx = Depends(view),
) -> Any:
    today = clock.utcnow().astimezone(station_tz(ctx.db)).date()
    d_to = date_to or today
    d_from = date_from or d_to - timedelta(days=6)
    if d_from > d_to:
        raise HTTPException(422, "Дата «С» позже даты «По»")
    if (d_to - d_from).days > 366:
        raise HTTPException(422, "Период не больше года")
    rep = qrs.report(ctx.db, d_from, d_to, queue_id)
    if format == "csv":
        cols, rows = qrs.csv_rows(rep)
        name = f"queues-{d_from}-{d_to}.csv"
        head = {"Content-Disposition": f'attachment; filename="{name}"'}
        return Response(rs.to_csv(cols, rows), media_type="text/csv; charset=utf-8",
                        headers=head)  # fmt: skip
    return rep
