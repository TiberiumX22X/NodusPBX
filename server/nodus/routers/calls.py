"""Журнал звонков и записи разговоров."""

from __future__ import annotations

import io
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import func, or_, select

from nodus import clock, csvsafe
from nodus.audit import write_audit
from nodus.countries import country_of
from nodus.deps import Ctx, require_permission
from nodus.models import Cdr, Recording, RecordingAccessLog, Transcript, Trunk, User
from nodus.models.calls import DIRECTIONS, DISPOSITIONS
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

router = APIRouter(prefix="/api", tags=["calls"])
view = require_permission("reports.view")
listen = require_permission("recordings.listen")
remove = require_permission("recordings.delete")
audit_view = require_permission("audit.view")


def _bound(db, d: date | None, end: bool) -> datetime | None:  # noqa: ANN001
    if d is None:
        return None
    tz = station_tz(db)
    day = d + timedelta(days=1) if end else d
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)


def _query(
    ctx: Ctx,
    date_from: date | None,
    date_to: date | None,
    q: str | None,
    extension: str | None,
    direction: str | None,
    disposition: str | None,
    has_recording: bool | None,
):
    stmt = select(Cdr)
    lo, hi = _bound(ctx.db, date_from, False), _bound(ctx.db, date_to, True)
    if lo:
        stmt = stmt.where(Cdr.started_at >= lo)
    if hi:
        stmt = stmt.where(Cdr.started_at < hi)
    if q and q.strip():
        like = f"%{q.strip().replace('%', '').replace('_', '')}%"
        stmt = stmt.where(or_(Cdr.caller.like(like), Cdr.callee.like(like)))
    if extension:
        stmt = stmt.where(or_(Cdr.caller == extension, Cdr.callee == extension,
                              Cdr.answered_by == extension))  # fmt: skip
    if direction:
        if direction not in DIRECTIONS:
            raise HTTPException(422, "Неизвестное направление")
        stmt = stmt.where(Cdr.direction == direction)
    if disposition:
        if disposition not in DISPOSITIONS:
            raise HTTPException(422, "Неизвестный итог звонка")
        stmt = stmt.where(Cdr.disposition == disposition)
    if has_recording is not None:
        live = select(Recording.cdr_id).where(Recording.deleted_at.is_(None))
        stmt = stmt.where(Cdr.id.in_(live) if has_recording else Cdr.id.not_in(live))
    return stmt


def _rows(ctx: Ctx, stmt, limit: int, offset: int) -> list[dict[str, Any]]:
    page = ctx.db.scalars(
        stmt.order_by(Cdr.started_at.desc(), Cdr.id.desc()).limit(limit).offset(offset)
    ).all()
    ids = [c.id for c in page]
    recs = {
        r.cdr_id: r
        for r in ctx.db.scalars(
            select(Recording).where(Recording.cdr_id.in_(ids), Recording.deleted_at.is_(None))
        )
    }
    trunks = {t.id: t.name for t in ctx.db.scalars(select(Trunk))}
    tstat = {
        rid: st for rid, st in ctx.db.execute(
            select(Transcript.recording_id, Transcript.status)
            .where(Transcript.recording_id.in_([r.id for r in recs.values()]))
        )
    }  # fmt: skip
    return [
        {
            "id": c.id,
            "started_at": c.started_at.isoformat(),
            "direction": c.direction,
            "caller": c.caller,
            "callee": c.callee,
            "caller_country": country_of(c.caller),
            "callee_country": country_of(c.callee),
            "answered_by": c.answered_by,
            "trunk": trunks.get(c.trunk_id),
            "duration_seconds": c.duration_seconds,
            "billsec": c.billsec,
            "disposition": c.disposition,
            "reason": c.reason,
            "suspicious": c.suspicious,
            "recording_id": recs[c.id].id if c.id in recs else None,
            "transcript": tstat.get(recs[c.id].id) if c.id in recs else None,
        }
        for c in page
    ]


@router.get("/calls")
def list_calls(
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    extension: str | None = None,
    direction: str | None = None,
    disposition: str | None = None,
    has_recording: bool | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    ctx: Ctx = Depends(view),
) -> dict[str, Any]:
    stmt = _query(ctx, date_from, date_to, q, extension, direction, disposition, has_recording)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {"total": total, "items": _rows(ctx, stmt, limit, offset)}


@router.get("/recordings")
def list_recordings(
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    extension: str | None = None,
    direction: str | None = None,
    min_seconds: int = Query(0, ge=0, le=86400),
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
    ctx: Ctx = Depends(listen),
) -> dict[str, Any]:
    """Все записи разговоров одним списком (только те, у которых файл ещё хранится)."""
    stmt = _query(ctx, date_from, date_to, q, extension, direction, None, True)
    if min_seconds:
        stmt = stmt.where(Cdr.billsec >= min_seconds)
    total = ctx.db.scalar(select(func.count()).select_from(stmt.subquery()))
    return {"total": total, "items": _rows(ctx, stmt, limit, offset)}


@router.get("/calls.csv")
def export_calls(
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    extension: str | None = None,
    direction: str | None = None,
    disposition: str | None = None,
    has_recording: bool | None = None,
    ctx: Ctx = Depends(view),
) -> Response:
    stmt = _query(ctx, date_from, date_to, q, extension, direction, disposition, has_recording)
    rows = _rows(ctx, stmt, 50000, 0)
    tz = station_tz(ctx.db)
    out = io.StringIO()
    w = csvsafe.writer(out, delimiter=";")
    w.writerow(["Время", "Направление", "Откуда", "Куда", "Ответил", "Линия", "Длительность, с",
                "Разговор, с", "Итог", "Причина", "Подозрительный", "Запись"])  # fmt: skip
    nobody = {"no_answer": "нет ответа", "busy": "занято", "failed": "сбой",
              "rejected": "отклонён", "in_progress": "идёт"}  # fmt: skip
    for r in rows:
        started = datetime.fromisoformat(r["started_at"]).astimezone(tz)
        w.writerow([started.strftime("%Y-%m-%d %H:%M:%S"), r["direction"], r["caller"], r["callee"],
                    r["answered_by"] or nobody.get(r["disposition"], "нет ответа"),
                    r["trunk"] or "", r["duration_seconds"], r["billsec"],
                    r["disposition"], r["reason"] or "", "да" if r["suspicious"] else "",
                    "да" if r["recording_id"] else ""])  # fmt: skip
    write_audit(
        ctx.db, "calls_exported", user_id=ctx.user.id, details={"rows": len(rows)}, ip=ctx.ip
    )
    ctx.db.commit()
    return Response(
        "﻿" + out.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="calls.csv"'},
    )


def _safe_file(ctx: Ctx, rec: Recording) -> Path:
    base = Path(str(get_setting(ctx.db, "recordings.dir"))).resolve()
    path = Path(rec.path).resolve()
    if base not in path.parents:  # путь из БД не должен выводить за папку записей
        raise HTTPException(404, "Файл записи недоступен")
    if not path.is_file():
        raise HTTPException(404, "Файл записи не найден на этом узле")
    return path


@router.get("/recordings/{rec_id}/audio")
def recording_audio(
    rec_id: int, request: Request, download: bool = False, ctx: Ctx = Depends(listen)
) -> FileResponse:
    rec = ctx.db.get(Recording, rec_id)
    if rec is None:
        raise HTTPException(404, "Запись не найдена")
    if rec.deleted_at is not None:
        raise HTTPException(410, "Срок хранения записи истёк, файл удалён")
    path = _safe_file(ctx, rec)
    rng = request.headers.get("range", "")
    if not rng or rng.startswith("bytes=0-"):  # перемотка не должна плодить записи журнала
        ctx.db.add(
            RecordingAccessLog(
                recording_id=rec.id,
                user_id=ctx.user.id,
                action="download" if download else "listen",
                ip_address=ctx.ip,
            )
        )
        ctx.db.commit()
    media = "audio/wav" if rec.format == "wav" else "application/octet-stream"
    return FileResponse(
        path,
        media_type=media,
        filename=f"call-{rec.cdr_id}.{rec.format}" if download else None,
        content_disposition_type="attachment" if download else "inline",
    )


@router.delete("/recordings/{rec_id}")
def delete_recording(rec_id: int, ctx: Ctx = Depends(remove)) -> dict[str, bool]:
    """Удаляет файл записи; строка в журнале остаётся с отметкой об удалении."""
    rec = ctx.db.get(Recording, rec_id)
    if rec is None or rec.deleted_at is not None:
        raise HTTPException(404, "Запись не найдена")
    try:
        _safe_file(ctx, rec).unlink()
    except HTTPException as e:
        if "не найден" not in str(e.detail):  # файла уже нет — это не помеха
            raise
    except OSError as e:
        raise HTTPException(500, f"Не удалось удалить файл записи: {e.strerror}") from e
    rec.deleted_at = clock.utcnow()
    write_audit(ctx.db, "recording_deleted", user_id=ctx.user.id, object_type="recording",
                object_id=rec.id, details={"call": rec.cdr_id}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"deleted": True}


@router.get("/recording-access")
def recording_access(
    limit: int = Query(100, ge=1, le=500), ctx: Ctx = Depends(audit_view)
) -> list[dict[str, Any]]:
    rows = ctx.db.execute(
        select(RecordingAccessLog, User.login)
        .join(User, User.id == RecordingAccessLog.user_id, isouter=True)
        .order_by(RecordingAccessLog.at.desc(), RecordingAccessLog.id.desc())
        .limit(limit)
    )
    return [
        {
            "id": a.id,
            "at": a.at.isoformat(),
            "user": login,
            "action": a.action,
            "recording_id": a.recording_id,
            "ip": a.ip_address,
        }  # fmt: skip
        for a, login in rows
    ]


@router.get("/calls/summary")
def calls_summary(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    from nodus import cdr_service as cdrs

    return cdrs.summary(ctx.db, clock.utcnow() - timedelta(days=1))
