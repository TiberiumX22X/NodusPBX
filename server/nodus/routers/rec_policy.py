"""Политика записи: режимы и список добавочных и линий."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from nodus import recording_policy as rp
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Extension, RecordingTarget, Setting, Trunk
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/recording-policy", tags=["recordings"])
view = require_permission("reports.view")
edit = require_permission("settings.edit")

Mode = Literal["all", "none", "selected", "except"]


class PolicyIn(BaseModel):
    internal_mode: Mode
    external_mode: Mode
    extension_ids: list[int] = Field(default_factory=list, max_length=5000)
    trunk_ids: list[int] = Field(default_factory=list, max_length=500)


def _state(ctx: Ctx) -> dict[str, Any]:
    db = ctx.db
    ext_ids, trunk_ids = rp.targets(db)
    exts = db.scalars(
        select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
    )
    trunks = db.scalars(select(Trunk).where(Trunk.is_deleted.is_(False)).order_by(Trunk.name))
    return {
        "enabled": bool(get_setting(db, "recordings.enabled")),
        "internal_mode": get_setting(db, "recordings.internal_mode"),
        "external_mode": get_setting(db, "recordings.external_mode"),
        "extensions": [
            {"id": e.id, "number": e.number, "name": e.name, "listed": e.id in ext_ids}
            for e in exts
        ],
        "trunks": [{"id": t.id, "name": t.name, "listed": t.id in trunk_ids} for t in trunks],
    }


@router.get("")
def get_policy(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return _state(ctx)


@router.put("")
def set_policy(body: PolicyIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    db = ctx.db
    ext_ids, trunk_ids = set(body.extension_ids), set(body.trunk_ids)
    if ext_ids:
        found = set(
            db.scalars(
                select(Extension.id).where(
                    Extension.id.in_(ext_ids), Extension.is_deleted.is_(False)
                )
            )
        )
        if found != ext_ids:
            raise HTTPException(422, "В списке есть несуществующий добавочный")
    if trunk_ids:
        found = set(
            db.scalars(select(Trunk.id).where(Trunk.id.in_(trunk_ids), Trunk.is_deleted.is_(False)))
        )
        if found != trunk_ids:
            raise HTTPException(422, "В списке есть несуществующая линия")
    old_ext, old_trunk = rp.targets(db)
    old = {
        "internal_mode": get_setting(db, "recordings.internal_mode"),
        "external_mode": get_setting(db, "recordings.external_mode"),
    }
    for key, val in (
        ("recordings.internal_mode", body.internal_mode),
        ("recordings.external_mode", body.external_mode),
    ):
        db.execute(
            update(Setting).where(Setting.key == key).values(value=val, updated_by=ctx.user.id)
        )
    db.execute(delete(RecordingTarget))
    db.flush()
    for i in sorted(ext_ids):
        db.add(RecordingTarget(extension_id=i))
    for i in sorted(trunk_ids):
        db.add(RecordingTarget(trunk_id=i))
    write_audit(
        db, "recording_policy_changed", user_id=ctx.user.id, object_type="recordings",
        details={"old": {**old, "extensions": sorted(old_ext), "trunks": sorted(old_trunk)},
                 "new": {"internal_mode": body.internal_mode, "external_mode": body.external_mode,
                         "extensions": sorted(ext_ids), "trunks": sorted(trunk_ids)}},
        ip=ctx.ip,
    )  # fmt: skip
    db.commit()
    return _state(ctx)
