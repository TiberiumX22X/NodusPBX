"""Узлы: состояние двух серверов (active/standby), репликация, предупреждения."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from nodus import ha as ha_mod
from nodus import recsync
from nodus.deps import Ctx, require_permission
from nodus.models import Event, Node, Recording

router = APIRouter(prefix="/api/nodes", tags=["nodes"])
manage = require_permission("nodes.manage")


@router.get("")
def nodes(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ha = ha_mod.read_status()
    rows = [
        {"id": n.id, "name": n.name, "address": n.address, "role": n.role, "version": n.version,
         "replication_status": n.replication_status, "updated_at": n.updated_at.isoformat()}
        for n in ctx.db.scalars(select(Node).order_by(Node.name))
    ]  # fmt: skip
    alerts = [
        {"id": a.id, "at": a.at.isoformat(), "level": a.level, "code": a.code, "message": a.title,
         "resolved": a.resolved_at is not None}
        for a in ctx.db.scalars(
            select(Event).where(Event.source == "ha").order_by(Event.id.desc()).limit(20)
        )
    ]  # fmt: skip
    pending = ctx.db.scalar(
        select(func.count()).select_from(Recording)
        .where(Recording.sync_status == "local", Recording.deleted_at.is_(None))
    ) or 0  # fmt: skip
    missing = ctx.db.scalar(
        select(func.count()).select_from(Recording).where(Recording.sync_status == "missing")
    ) or 0  # fmt: skip
    sync = {"pending": pending, "missing": missing, "last": recsync.read_status(ctx.db)}
    return {
        "enabled": ha is not None,
        "ha": ha,
        "nodes": rows,
        "alerts": alerts,
        "recordings": sync,
    }
