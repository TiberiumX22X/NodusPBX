"""Расшифровки записей разговоров: состояние, модель, поиск по тексту."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from nodus import maintenance_service as ms
from nodus import transcribe_service as ts
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.upload import read_limited

router = APIRouter(prefix="/api/transcripts", tags=["transcripts"])
listen = require_permission("recordings.listen")
manage = require_permission("settings.edit")


@router.get("/status")
def status(ctx: Ctx = Depends(listen)) -> dict[str, Any]:
    return ts.status(ctx.db)


@router.get("")
def items(
    q: str = Query("", max_length=200),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    ctx: Ctx = Depends(listen),
) -> dict[str, Any]:
    total, rows = ts.search(ctx.db, q, limit, offset)
    return {"total": total, "items": rows}


@router.post("/model")
async def upload_model(request: Request, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    blob = await read_limited(request, ts.MAX_MODEL_BYTES, "300 МБ")
    try:
        ts.install_model(ctx.db, blob)
    except ts.TranscribeError as e:
        raise HTTPException(e.status, str(e)) from e
    except OSError as e:
        raise HTTPException(500, f"Не удалось записать модель: {e.strerror or e}") from e
    write_audit(ctx.db, "transcribe_model_loaded", user_id=ctx.user.id, object_type="transcribe",
                object_id=None, details={"bytes": len(blob)}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ts.status(ctx.db)


def _audit(ctx: Ctx, action: str, details: dict[str, Any] | None = None) -> None:
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type="transcribe", object_id=None,
                details=details, ip=ctx.ip)  # fmt: skip


@router.post("/enable")
def enable(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ts.set_enabled(ctx.db, True)
    _audit(ctx, "transcribe_enabled")
    ctx.db.commit()
    return ts.status(ctx.db)


@router.post("/disable")
def disable(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ts.set_enabled(ctx.db, False)
    _audit(ctx, "transcribe_disabled")
    ctx.db.commit()
    return ts.status(ctx.db)


@router.post("/reload", status_code=202)
def reload(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Попросить фоновую службу заново загрузить модель; итог появится в состоянии."""
    ts.request_reload(ctx.db)
    _audit(ctx, "transcribe_reload")
    ctx.db.commit()
    return ts.status(ctx.db)


@router.get("/log")
def worker_log(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Последние строки журнала фоновой службы, относящиеся к расшифровке."""
    try:
        lines = ms.read_log(ctx.db, "agi", lines=60, contains="transcribe", level="")
    except ms.MaintError as e:
        raise HTTPException(e.status, str(e)) from e
    return {"lines": lines}


@router.post("/{recording_id}/transcribe", status_code=202)
def transcribe_now(recording_id: int, ctx: Ctx = Depends(listen)) -> dict[str, str]:
    """Поставить запись на расшифровку вручную; работает и при выключенном автоматическом режиме."""
    if not ts.model_ready(ctx.db):
        raise HTTPException(409, "Языковая модель не загружена: загрузите её выше")
    try:
        state = ts.enqueue(ctx.db, recording_id)
    except ts.TranscribeError as e:
        raise HTTPException(e.status, str(e)) from e
    _audit(ctx, "transcribe_requested", {"recording_id": recording_id})
    ctx.db.commit()
    return {"status": state}


@router.post("/{recording_id}/retry")
def retry(recording_id: int, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    if not ts.retry(ctx.db, recording_id):
        raise HTTPException(404, "Расшифровки нет")
    ctx.db.commit()
    return {"status": "queued"}
