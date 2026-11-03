"""Применение сетевых настроек (перезапуск Asterisk) кнопкой из портала."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from nodus import apply_service as ap
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission

router = APIRouter(prefix="/api/network", tags=["network"])
manage = require_permission("nodes.manage")


@router.get("/apply")
def get_status(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    return ap.status(ctx.db)


@router.post("/apply", status_code=202)
def apply_now(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        ap.request(ctx.db)
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    write_audit(ctx.db, "network_apply_requested", user_id=ctx.user.id, object_type="network",
                details={"fingerprint": ap.fingerprint(ctx.db)}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.status(ctx.db)
