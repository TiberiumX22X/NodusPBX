"""Табло для большого экрана: сводка, добавочные по состоянию, ожидающие вызовы, тревоги."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from nodus import alert_service as als
from nodus import dispatch_live
from nodus import dispatch_service as ds
from nodus import wallboard_service as ws
from nodus.deps import Ctx, require_permission
from nodus.routers.monitor import snapshot

router = APIRouter(prefix="/api/wallboard", tags=["wallboard"])
view = require_permission("reports.view")


@router.get("")
def wallboard(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    snap = snapshot(ctx.db)
    s = snap["summary"]
    channels = dispatch_live.snapshot(ds.ami_factory)
    live = channels is not None
    board = (dispatch_live.state(ctx.db, "", channels)["board"] if live else ds.board(ctx.db))
    board = [b for b in board if b["state"] != "disabled"]
    connections = ws.conversations(channels or [], board)
    ws.enrich(board, connections, ws.usage(ctx.db))
    count = {k: sum(1 for b in board if b["state"] == k) for k in ds.STATE_TITLES}
    waiting = []
    for c in ds._active(ctx.db):
        if c.direction != "inbound" or c.answered_at is not None:
            continue
        if live:
            linked = [r for r in channels if c.uniqueid in (r.get("Uniqueid"), r.get("Linkedid"))]
            if not linked or any(r.get("BridgeId") and r.get("ChannelStateDesc") == "Up"
                                 for r in linked):
                continue
        waiting.append({"caller": c.caller, "seconds": ds._seconds(c)})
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
            "calls_now": len(connections) if live else s["calls_now"],
            "calls_today": s["calls_today"],
            "missed_today": s["missed_today"],
            "extensions": s["extensions"],
            "online": s["online"],
            "offline": s["offline"],
        },  # fmt: skip
        "counts": count,
        "waiting": waiting,
        "board": board,
        "connections": connections,
        "live": live,
        "usage_period_days": ws.PERIOD_DAYS,
        "alerts": alerts,
    }
