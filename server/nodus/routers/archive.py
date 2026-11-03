"""Внешний архив: состояние и проверка хранилища."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from nodus import apply_service as ap
from nodus import archive_service as arc
from nodus import secrets_store
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/archive", tags=["archive"])
manage = require_permission("nodes.manage")


@router.get("")
def state(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    mode = get_setting(ctx.db, "archive.mode")
    return {
        "enabled": bool(get_setting(ctx.db, "archive.enabled")),
        "mode": mode,
        "target": get_setting(ctx.db, "archive.path" if mode == "path" else "archive.host"),
        "share": get_setting(ctx.db, "archive.share"),
        "mounted": arc.is_mounted() if mode in arc.MOUNTED_MODES else None,
        "mount_point": str(arc.mount_point()),
        "has_password": secrets_store.has(ctx.db, arc.SECRET_KEY),
        "helper": ap.helper_installed(),
        "job": ap.job(),
        "pending": arc.pending(ctx.db),
        "archived": arc.archived(ctx.db),
        "last": arc.read_status(ctx.db),
    }


@router.post("/test")
def test(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        note, ok = arc.test_target(ctx.db), True
    except arc.ArchiveError as e:
        note, ok = str(e), False
    write_audit(ctx.db, "archive_tested", user_id=ctx.user.id, object_type="archive",
                details={"ok": ok}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"ok": ok, "note": note}


class PasswordIn(BaseModel):
    password: str = Field(max_length=200)


@router.put("/password")
def set_password(body: PasswordIn, ctx: Ctx = Depends(manage)) -> dict[str, bool]:
    """Пароль SMB: хранится зашифрованным, обратно не отдаётся."""
    if "\n" in body.password or "\r" in body.password or "\x00" in body.password:
        raise HTTPException(422, "В пароле нельзя использовать переводы строк")
    if body.password:
        secrets_store.put(ctx.db, arc.SECRET_KEY, body.password, ctx.user.id)
    else:
        secrets_store.drop(ctx.db, arc.SECRET_KEY)
    write_audit(ctx.db, "archive_password_set", user_id=ctx.user.id, object_type="archive",
                details={"cleared": not body.password}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"has_password": bool(body.password)}


@router.post("/mount", status_code=202)
def mount(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if get_setting(ctx.db, "archive.mode") not in arc.MOUNTED_MODES:
        raise HTTPException(409, "Подключение нужно только для способов SMB и NFS")
    try:
        arc.mount_request(ctx.db)
    except arc.ArchiveError as e:
        raise HTTPException(422, str(e)) from e
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    write_audit(
        ctx.db, "archive_mount_started", user_id=ctx.user.id, object_type="archive", ip=ctx.ip
    )
    ctx.db.commit()
    return ap.job()


@router.post("/unmount", status_code=202)
def unmount(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        ap.submit("archive-unmount")
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    write_audit(
        ctx.db, "archive_unmount_started", user_id=ctx.user.id, object_type="archive", ip=ctx.ip
    )
    ctx.db.commit()
    return ap.job()
