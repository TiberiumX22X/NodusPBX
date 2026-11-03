"""Аварийное оповещение: сценарии, запуск, отбой, активные тревоги и журнал."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from nodus import alert_service as als
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any, require_permission
from nodus.models import AlertScenario, Group, PageJob, SoundFile, User

router = APIRouter(prefix="/api/alerts", tags=["alerts"])
see = require_any("alert.send", "alert.manage")
send = require_permission("alert.send")
manage = require_permission("alert.manage")


class ScenarioIn(BaseModel):
    name: str
    kind: str
    sound_id: int | None = None
    clear_sound_id: int | None = None
    mode: str = "sip"
    group_ids: list[int] = []
    repeat_count: int = 1
    repeat_pause: int = 30
    enabled: bool = True
    note: str | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        if v not in als.KINDS:
            raise ValueError("Вид: пожар, ЧС, учебная тревога или информирование")
        return v

    @field_validator("mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v not in ("sip", "multicast"):
            raise ValueError("Способ: sip или multicast")
        return v

    @field_validator("repeat_count")
    @classmethod
    def _rc(cls, v: int) -> int:
        if not 1 <= v <= 10:
            raise ValueError("Повторов: от 1 до 10")
        return v

    @field_validator("repeat_pause")
    @classmethod
    def _rp(cls, v: int) -> int:
        if not 5 <= v <= 600:
            raise ValueError("Пауза между повторами: от 5 до 600 секунд")
        return v


def _sound_name(ctx: Ctx, sid: int | None) -> str | None:
    s = ctx.db.get(SoundFile, sid) if sid else None
    return s.name if s else None


def _view(ctx: Ctx, sc: AlertScenario) -> dict[str, Any]:
    groups = {g.id: g.name for g in ctx.db.scalars(select(Group))}
    last = ctx.db.scalar(select(PageJob).where(PageJob.scenario_id == sc.id)
                         .order_by(PageJob.id.desc()).limit(1))  # fmt: skip
    return {
        "id": sc.id, "name": sc.name, "kind": sc.kind, "kind_title": als.KINDS[sc.kind],
        "sound_id": sc.sound_id, "sound": _sound_name(ctx, sc.sound_id),
        "clear_sound_id": sc.clear_sound_id, "clear_sound": _sound_name(ctx, sc.clear_sound_id),
        "mode": sc.mode, "group_ids": list(sc.group_ids),
        "audience": [groups.get(g, "?") for g in sc.group_ids] or ["Все телефоны"],
        "repeat_count": sc.repeat_count, "repeat_pause": sc.repeat_pause,
        "enabled": sc.enabled, "note": sc.note,
        "active": bool(als.active_jobs(ctx.db, sc.id)),
        "last_at": last.created_at.isoformat() if last else None,
    }  # fmt: skip


def _job_view(ctx: Ctx, j: PageJob, users: dict[int, str]) -> dict[str, Any]:
    return {
        "id": j.id, "created_at": j.created_at.isoformat(),
        "scenario": j.scenario_name, "kind": j.kind,
        "kind_title": "Отбой" if j.kind == "clear" else als.KINDS.get(j.kind or "", ""),
        "by": users.get(j.started_by or 0, "—"), "status": j.status, "mode": j.mode,
        "total": j.total, "answered": j.answered, "busy": j.busy, "no_answer": j.no_answer,
        "failed": j.failed, "repeat_count": j.repeat_count, "error": j.error,
        "finished_at": j.finished_at.isoformat() if j.finished_at else None,
    }  # fmt: skip


def _users(ctx: Ctx) -> dict[int, str]:
    return {u.id: (u.full_name or u.login) for u in ctx.db.scalars(select(User))}


def _get(ctx: Ctx, sid: int) -> AlertScenario:
    sc = ctx.db.get(AlertScenario, sid)
    if sc is None:
        raise HTTPException(404, "Сценарий не найден")
    return sc


def _check_refs(ctx: Ctx, body: ScenarioIn) -> None:
    for sid in (body.sound_id, body.clear_sound_id):
        if sid and ctx.db.get(SoundFile, sid) is None:
            raise HTTPException(422, "Голосового файла нет в библиотеке")
    try:
        als.audience_of(ctx.db, body.group_ids)
    except als.AlertError as e:
        raise HTTPException(e.status, str(e)) from e


def _fill(sc: AlertScenario, body: ScenarioIn, ctx: Ctx) -> None:
    sc.name, sc.kind, sc.sound_id, sc.clear_sound_id = (body.name, body.kind, body.sound_id,
                                                        body.clear_sound_id)  # fmt: skip
    sc.mode, sc.group_ids = body.mode, sorted(set(body.group_ids))
    sc.repeat_count, sc.repeat_pause = body.repeat_count, body.repeat_pause
    sc.enabled, sc.note, sc.updated_by = body.enabled, (body.note or None), ctx.user.id


def _audit(ctx: Ctx, action: str, sc: AlertScenario | None, details: dict[str, Any]) -> None:
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type="alert_scenario",
                object_id=sc.id if sc else None, details=details, ip=ctx.ip)  # fmt: skip


@router.get("/scenarios")
def scenarios(ctx: Ctx = Depends(see)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(AlertScenario).order_by(AlertScenario.kind, AlertScenario.name))
    return [_view(ctx, s) for s in rows]


@router.post("/scenarios", status_code=201)
def create(body: ScenarioIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _check_refs(ctx, body)
    sc = AlertScenario()
    _fill(sc, body, ctx)
    ctx.db.add(sc)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Сценарий с таким названием уже есть") from e
    _audit(ctx, "alert_scenario_created", sc, {"name": sc.name, "kind": sc.kind})
    ctx.db.commit()
    return _view(ctx, sc)


@router.put("/scenarios/{sid}")
def update(sid: int, body: ScenarioIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    sc = _get(ctx, sid)
    _check_refs(ctx, body)
    _fill(sc, body, ctx)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Сценарий с таким названием уже есть") from e
    _audit(ctx, "alert_scenario_changed", sc, {"name": sc.name, "kind": sc.kind})
    ctx.db.commit()
    return _view(ctx, sc)


@router.delete("/scenarios/{sid}")
def remove(sid: int, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    sc = _get(ctx, sid)
    if als.active_jobs(ctx.db, sc.id):
        raise HTTPException(409, "Тревога по этому сценарию идёт: сначала дайте отбой")
    _audit(ctx, "alert_scenario_deleted", sc, {"name": sc.name})
    ctx.db.delete(sc)
    ctx.db.commit()
    return {"status": "deleted"}


@router.post("/scenarios/{sid}/launch", status_code=201)
def launch(sid: int, ctx: Ctx = Depends(send)) -> dict[str, Any]:
    sc = _get(ctx, sid)
    try:
        job = als.launch(ctx.db, ctx.user.id, sc)
    except als.AlertError as e:
        raise HTTPException(e.status, str(e)) from e
    _audit(ctx, "alert_launched", sc, {"name": sc.name, "kind": sc.kind, "job": job.id,
                                       "total": job.total})  # fmt: skip
    ctx.db.commit()
    return _job_view(ctx, job, _users(ctx))


@router.post("/scenarios/{sid}/clear")
def clear(sid: int, ctx: Ctx = Depends(send)) -> dict[str, Any]:
    sc = _get(ctx, sid)
    stopped, job = als.clear(ctx.db, ctx.user.id, sc)
    _audit(ctx, "alert_cleared", sc, {"name": sc.name, "stopped": stopped,
                                      "clear_message": bool(job)})  # fmt: skip
    ctx.db.commit()
    return {"stopped": stopped, "clear_message": bool(job)}


@router.get("/active")
def active(ctx: Ctx = Depends(see)) -> list[dict[str, Any]]:
    users = _users(ctx)
    return [_job_view(ctx, j, users) for j in als.active_jobs(ctx.db)]


@router.get("/log")
def log(ctx: Ctx = Depends(see)) -> list[dict[str, Any]]:
    users = _users(ctx)
    rows = ctx.db.scalars(select(PageJob).where(PageJob.kind.is_not(None))
                          .order_by(PageJob.id.desc()).limit(50))  # fmt: skip
    return [_job_view(ctx, j, users) for j in rows]
