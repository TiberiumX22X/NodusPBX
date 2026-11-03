"""Табло для большого экрана: сводка, добавочные по состоянию, ожидающие вызовы, тревоги."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from nodus import alert_service as als
from nodus import dispatch_service as ds
from nodus.deps import Ctx, require_permission
from nodus.routers.monitor import snapshot

router = APIRouter(prefix="/api/wallboard", tags=["wallboard"])
view = require_permission("reports.view")


@router.get("")
def wallboard(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    snap = snapshot(ctx.db)
    s = snap["summary"]
    board = ds.board(ctx.db)
    count = {k: sum(1 for b in board if b["state"] == k) for k in ds.STATE_TITLES}
    waiting = [{"caller": c.caller, "seconds": ds._seconds(c)} for c in ds._active(ctx.db)
               if c.direction == "inbound" and c.answered_at is None]  # fmt: skip
    alerts = [
        {
            "id": j.id, "scenario": j.scenario_name, "kind": j.kind, "answered": j.answered,
            "kind_title": "Отбой" if j.kind == "clear" else als.KINDS.get(j.kind or "", ""),
            "total": j.total,
        }
        for j in als.active_jobs(ctx.db)
    ]  # fmt: skip
    return {
        "summary": {
            "calls_now": s["calls_now"],
            "calls_today": s["calls_today"],
            "missed_today": s["missed_today"],
            "extensions": s["extensions"],
            "online": s["online"],
            "offline": s["offline"],
        },  # fmt: skip
        "counts": count,
        "waiting": waiting,
        "board": [b for b in board if b["state"] != "disabled"],
        "alerts": alerts,
    }
