"""Оповещение: адресаты, запуск, история и отмена."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select

from nodus import paging_service as ps
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Group, PageItem, PageJob, SoundFile

router = APIRouter(prefix="/api/paging", tags=["paging"])
send = require_permission("paging.send")


class PageIn(BaseModel):
    sound_id: int
    mode: str = "sip"
    group_ids: list[int] | None = None  # None — все телефоны

    @field_validator("mode")
    @classmethod
    def _m(cls, v: str) -> str:
        if v not in ps.MODES:
            raise ValueError("Способ: sip или multicast")
        return v


def _view(j: PageJob, items: bool = False, ctx: Ctx | None = None) -> dict[str, Any]:
    out = {
        "id": j.id, "created_at": j.created_at.isoformat(), "sound": j.sound_name, "mode": j.mode,
        "status": j.status, "total": j.total, "answered": j.answered, "busy": j.busy,
        "no_answer": j.no_answer, "failed": j.failed,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "finished_at": j.finished_at.isoformat() if j.finished_at else None,
        "audience": j.audience, "error": j.error,
    }  # fmt: skip
    if items and ctx is not None:
        rows = ctx.db.scalars(select(PageItem).where(PageItem.job_id == j.id).order_by(PageItem.id))
        out["items"] = [{"number": r.number, "result": r.result} for r in rows]
    return out


@router.get("/audience")
def audience(ctx: Ctx = Depends(send)) -> dict[str, Any]:
    return ps.audience_info(ctx.db)


@router.post("", status_code=201)
def start(body: PageIn, ctx: Ctx = Depends(send)) -> dict[str, Any]:
    sound = ctx.db.get(SoundFile, body.sound_id)
    if sound is None:
        raise HTTPException(422, "Выберите голосовое сообщение из библиотеки")
    if body.group_ids is None:
        aud: dict[str, Any] = {"kind": "all"}
    else:
        found = set(
            ctx.db.scalars(
                select(Group.id).where(Group.id.in_(body.group_ids), Group.kind == "division")
            )
        )
        if not body.group_ids or found != set(body.group_ids):
            raise HTTPException(422, "Выберите существующие группы")
        aud = {"kind": "groups", "group_ids": sorted(found)}
    try:
        job = ps.create_job(ctx.db, ctx.user.id, sound, body.mode, aud)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    write_audit(ctx.db, "paging_started", user_id=ctx.user.id, object_type="paging",
                object_id=job.id, details={"sound": sound.name, "mode": body.mode,
                "audience": aud, "total": job.total}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(job)


@router.get("/jobs")
def jobs(ctx: Ctx = Depends(send)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(PageJob).order_by(PageJob.id.desc()).limit(30))
    return [_view(j) for j in rows]


@router.get("/jobs/{jid}")
def job(jid: int, ctx: Ctx = Depends(send)) -> dict[str, Any]:
    j = ctx.db.get(PageJob, jid)
    if j is None:
        raise HTTPException(404, "Запуск не найден")
    return _view(j, items=True, ctx=ctx)


@router.post("/jobs/{jid}/cancel")
def cancel(jid: int, ctx: Ctx = Depends(send)) -> dict[str, Any]:
    j = ctx.db.get(PageJob, jid)
    if j is None:
        raise HTTPException(404, "Запуск не найден")
    if j.status not in ("queued", "running"):
        raise HTTPException(409, "Оповещение уже завершено")
    if j.status == "queued":
        j.status = "cancelled"
    j.cancel_requested = True
    write_audit(ctx.db, "paging_cancelled", user_id=ctx.user.id, object_type="paging",
                object_id=j.id, details={}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(j)
