"""Выгрузка и загрузка всей конфигурации станции одним зашифрованным файлом (право nodes.manage)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from nodus import clock
from nodus import config_service as cs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.upload import read_limited

router = APIRouter(prefix="/api/config", tags=["config"])
manage = require_permission("nodes.manage")
MAX_BYTES = 20 * 1024 * 1024


class ExportIn(BaseModel):
    passphrase: str


@router.post("/export")
def export(body: ExportIn, ctx: Ctx = Depends(manage)) -> Response:
    try:
        blob = cs.export_file(ctx.db, body.passphrase)
    except cs.ConfigError as e:
        raise HTTPException(e.status, str(e)) from e
    write_audit(ctx.db, "config_exported", user_id=ctx.user.id, object_type="config",
                object_id=None, details={"bytes": len(blob)}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    name = quote(f"nodus-config-{clock.utcnow().strftime('%Y%m%d-%H%M')}.nodus")
    return Response(blob, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})  # fmt: skip


@router.post("/import")
async def import_(
    request: Request,
    confirm: bool = False,
    x_passphrase: str = Header(""),
    ctx: Ctx = Depends(manage),
) -> dict[str, Any]:
    blob = await read_limited(request, MAX_BYTES, "20 МБ")
    if not blob:
        raise HTTPException(422, "Файл пустой")
    try:
        res = cs.import_file(ctx.db, blob, unquote(x_passphrase), confirm=confirm)
    except cs.ConfigError as e:
        ctx.db.rollback()
        raise HTTPException(e.status, str(e)) from e
    if confirm:
        write_audit(ctx.db, "config_imported", user_id=ctx.user.id, object_type="config",
                    object_id=None, details={"counts": res["counts"]}, ip=ctx.ip)  # fmt: skip
        ctx.db.commit()
    return res
