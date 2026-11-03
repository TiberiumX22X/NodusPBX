"""Диск: состояние разделов узла и ручная автоочистка записей."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from nodus import disk_service
from nodus.deps import Ctx, require_permission
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/disk", tags=["disk"])
view = require_permission("reports.view")
edit = require_permission("settings.edit")


class CleanIn(BaseModel):
    confirm: bool = False


@router.get("")
def state(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    db = ctx.db
    return {
        "partitions": disk_service.status(db),
        "warn_percent": get_setting(db, "disk.warn_percent"),
        "critical_percent": get_setting(db, "disk.critical_percent"),
        "autoclean_enabled": get_setting(db, "disk.autoclean_enabled"),
        "autoclean_percent": get_setting(db, "disk.autoclean_percent"),
        "autoclean_target_percent": get_setting(db, "disk.autoclean_target_percent"),
        "min_keep_days": get_setting(db, "disk.min_keep_days"),
    }


@router.post("/autoclean")
def run_autoclean(body: CleanIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Очистить самые старые записи сейчас, до целевого заполнения (нужно подтверждение)."""
    if not body.confirm:
        raise HTTPException(422, "Подтвердите удаление записей (confirm: true)")
    out = disk_service.autoclean(ctx.db, force=True, user_id=ctx.user.id)
    disk_service.check(ctx.db)
    ctx.db.commit()
    return out
