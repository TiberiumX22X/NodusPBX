"""Резервные копии: список, создание, скачивание, проверка, удаление."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from nodus import backup_service as bs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission

router = APIRouter(prefix="/api/backups", tags=["backups"])
manage = require_permission("nodes.manage")


def _path(ctx: Ctx, name: str):
    try:
        return bs.path_of(ctx.db, name)
    except bs.BackupError as e:
        raise HTTPException(404 if "не найдена" in str(e) else 422, str(e)) from e


@router.get("")
def items(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    from nodus.settings_store import get_setting

    return {"items": bs.listing(ctx.db), "dir": str(bs.backup_dir(ctx.db)),
            "enabled": bool(get_setting(ctx.db, "backup.enabled"))}  # fmt: skip


@router.post("", status_code=201)
def create(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        path = bs.create(ctx.db, "manual")
    except bs.BackupError as e:
        raise HTTPException(500, f"Копия не сделана: {e}") from e
    write_audit(ctx.db, "backup_created", user_id=ctx.user.id, object_type="backup",
                object_id=path.name, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"name": path.name, "size": path.stat().st_size}


@router.post("/{name}/verify")
def verify(name: str, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        m = bs.verify(_path(ctx, name))
    except bs.BackupError as e:
        raise HTTPException(422, str(e)) from e
    return {"ok": True, "version": m.get("version"), "migration": m.get("migration"),
            "created_at": m.get("created_at"), "files": sorted(m.get("files", {}))}  # fmt: skip


@router.get("/{name}")
def download(name: str, ctx: Ctx = Depends(manage)) -> StreamingResponse:
    path = _path(ctx, name)
    write_audit(ctx.db, "backup_downloaded", user_id=ctx.user.id, object_type="backup",
                object_id=name, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return StreamingResponse(
        bs.stream(path),
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Content-Length": str(path.stat().st_size),
        },  # fmt: skip
    )


@router.delete("/{name}")
def delete(name: str, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    _path(ctx, name).unlink()
    write_audit(ctx.db, "backup_deleted", user_id=ctx.user.id, object_type="backup",
                object_id=name, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "deleted"}
