"""Группы вызова, расписания и праздники, конференц-комнаты."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from nodus import callflow_service as cf
from nodus import clock, conference_service
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any, require_permission
from nodus.models import (
    ConferenceRoom,
    Extension,
    RingGroup,
    RingGroupMember,
    Schedule,
    ScheduleHoliday,
)

router = APIRouter(prefix="/api", tags=["callflow"])
edit = require_permission("routes.edit")
NUMBER_RE = re.compile(r"^[0-9]{1,32}$")


def _number(v: str) -> str:
    v = v.strip()
    if not NUMBER_RE.match(v):
        raise ValueError("Номер: только цифры")
    return v


def _name(v: str) -> str:
    v = v.strip()
    if not v or len(v) > 128:
        raise ValueError("Название: от 1 до 128 знаков")
    return v


def _audit(ctx: Ctx, action: str, obj_type: str, obj_id: int, details: dict[str, Any]) -> None:
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type=obj_type, object_id=obj_id,
                details=details, ip=ctx.ip)  # fmt: skip


def _guard_delete(ctx: Ctx, kind: str, obj_id: int) -> None:
    used = cf.usages(ctx.db, kind, obj_id)
    if used:
        raise HTTPException(409, "Используется: " + ", ".join(used))


# ---- группы вызова -------------------------------------------------------------------------


class RingGroupIn(BaseModel):
    number: str
    name: str
    strategy: str = "ringall"
    timeout_seconds: int = 20
    fallback_type: str = "none"
    fallback_id: int | None = None
    member_ids: list[int] = []

    _n = field_validator("number")(lambda cls, v: _number(v))
    _nm = field_validator("name")(lambda cls, v: _name(v))

    @field_validator("strategy")
    @classmethod
    def _s(cls, v: str) -> str:
        if v not in ("ringall", "linear", "memory"):
            raise ValueError("Порядок: ringall, linear или memory")
        return v

    @field_validator("timeout_seconds")
    @classmethod
    def _t(cls, v: int) -> int:
        if not 5 <= v <= 600:
            raise ValueError("Таймаут: от 5 до 600 с")
        return v


def _rg_view(ctx: Ctx, g: RingGroup) -> dict[str, Any]:
    members = ctx.db.execute(
        select(Extension.id, Extension.number, Extension.name)
        .join(RingGroupMember, RingGroupMember.extension_id == Extension.id)
        .where(RingGroupMember.ring_group_id == g.id, Extension.is_deleted.is_(False))
        .order_by(RingGroupMember.position)
    ).all()
    return {
        "id": g.id,
        "number": g.number,
        "name": g.name,
        "strategy": g.strategy,
        "timeout_seconds": g.timeout_seconds,
        "fallback_type": g.fallback_type,
        "fallback_id": g.fallback_id,
        "fallback": cf.dest_label(ctx.db, g.fallback_type, g.fallback_id),
        "members": [{"id": m[0], "number": m[1], "name": m[2]} for m in members],
    }


def _rg_apply(ctx: Ctx, g: RingGroup, body: RingGroupIn) -> None:
    db = ctx.db
    if body.fallback_type not in ("none", "extension", "ring_group"):
        raise HTTPException(422, "Если не ответили: добавочный, группа или отбой")
    cf.validate_dest(db, body.fallback_type, body.fallback_id)
    if body.fallback_type == "ring_group" and body.fallback_id == g.id:
        raise HTTPException(422, "Группа не может отправлять вызов сама себе")
    ids = list(dict.fromkeys(body.member_ids))
    found = {
        e.id
        for e in db.scalars(
            select(Extension).where(Extension.id.in_(ids), Extension.is_deleted.is_(False))
        )
    }
    if found != set(ids):
        raise HTTPException(422, "Среди участников есть несуществующий добавочный")
    g.number, g.name, g.strategy = body.number, body.name, body.strategy
    g.timeout_seconds, g.fallback_type = body.timeout_seconds, body.fallback_type
    g.fallback_id = body.fallback_id if body.fallback_type != "none" else None
    g.updated_by = ctx.user.id
    db.flush()
    db.query(RingGroupMember).filter(RingGroupMember.ring_group_id == g.id).delete()
    for pos, eid in enumerate(ids):
        db.add(RingGroupMember(ring_group_id=g.id, extension_id=eid, position=pos))
    db.flush()


@router.get("/ring-groups")
def list_ring_groups(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [_rg_view(ctx, g) for g in ctx.db.scalars(select(RingGroup).order_by(RingGroup.number))]


@router.post("/ring-groups", status_code=201)
def create_ring_group(body: RingGroupIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    cf.check_new_number(ctx.db, body.number)
    g = RingGroup(number=body.number, name=body.name)
    ctx.db.add(g)
    try:
        _rg_apply(ctx, g, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Группа с таким названием или номером уже есть") from e
    _audit(ctx, "ring_group_created", "ring_group", g.id, {"number": g.number, "name": g.name})
    ctx.db.commit()
    return _rg_view(ctx, g)


def _rg_or_404(ctx: Ctx, gid: int) -> RingGroup:
    g = ctx.db.get(RingGroup, gid)
    if g is None:
        raise HTTPException(404, "Группа вызова не найдена")
    return g


@router.put("/ring-groups/{gid}")
def update_ring_group(gid: int, body: RingGroupIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    g = _rg_or_404(ctx, gid)
    cf.check_new_number(ctx.db, body.number, ("ring_group", g.id))
    try:
        _rg_apply(ctx, g, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Группа с таким названием или номером уже есть") from e
    _audit(ctx, "ring_group_changed", "ring_group", g.id, {"number": g.number, "name": g.name})
    ctx.db.commit()
    return _rg_view(ctx, g)


@router.delete("/ring-groups/{gid}")
def delete_ring_group(gid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    g = _rg_or_404(ctx, gid)
    _guard_delete(ctx, "ring_group", g.id)
    _audit(ctx, "ring_group_deleted", "ring_group", g.id, {"number": g.number, "name": g.name})
    ctx.db.delete(g)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- расписания ------------------------------------------------------------------------------


class HolidayIn(BaseModel):
    day: date
    name: str

    _nm = field_validator("name")(lambda cls, v: _name(v))


class ScheduleIn(BaseModel):
    name: str
    timezone: str | None = None
    hours: dict[str, Any] = {}
    holidays: list[HolidayIn] = []
    main_type: str = "none"
    main_id: int | None = None
    alt_type: str = "none"
    alt_id: int | None = None

    _nm = field_validator("name")(lambda cls, v: _name(v))

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if not v:
            return None
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError, OSError) as e:
            raise ValueError("Неизвестный часовой пояс (пример: Asia/Yekaterinburg)") from e
        return v


def _sch_view(ctx: Ctx, s: Schedule) -> dict[str, Any]:
    hol = ctx.db.scalars(
        select(ScheduleHoliday)
        .where(ScheduleHoliday.schedule_id == s.id)
        .order_by(ScheduleHoliday.day)
    )
    return {
        "id": s.id,
        "name": s.name,
        "timezone": s.timezone,
        "hours": s.hours or {},
        "holidays": [{"day": h.day.isoformat(), "name": h.name} for h in hol],
        "main_type": s.main_type,
        "main_id": s.main_id,
        "main": cf.dest_label(ctx.db, s.main_type, s.main_id),
        "alt_type": s.alt_type,
        "alt_id": s.alt_id,
        "alt": cf.dest_label(ctx.db, s.alt_type, s.alt_id),
    }


def _sch_apply(ctx: Ctx, s: Schedule, body: ScheduleIn) -> None:
    db = ctx.db
    cf.validate_dest(db, body.main_type, body.main_id)
    cf.validate_dest(db, body.alt_type, body.alt_id)
    days = [h.day for h in body.holidays]
    if len(days) != len(set(days)):
        raise HTTPException(422, "Праздник на одну дату указан дважды")
    s.name, s.timezone = body.name, body.timezone
    s.hours = cf.validate_hours(body.hours)
    s.main_type, s.main_id = body.main_type, body.main_id if body.main_type != "none" else None
    s.alt_type, s.alt_id = body.alt_type, body.alt_id if body.alt_type != "none" else None
    s.updated_by = ctx.user.id
    db.flush()
    db.query(ScheduleHoliday).filter(ScheduleHoliday.schedule_id == s.id).delete()
    for h in body.holidays:
        db.add(ScheduleHoliday(schedule_id=s.id, day=h.day, name=h.name))
    db.flush()


@router.get("/schedules")
def list_schedules(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [_sch_view(ctx, s) for s in ctx.db.scalars(select(Schedule).order_by(Schedule.name))]


@router.post("/schedules", status_code=201)
def create_schedule(body: ScheduleIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    s = Schedule(name=body.name)
    ctx.db.add(s)
    try:
        _sch_apply(ctx, s, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Расписание с таким названием уже есть") from e
    _audit(ctx, "schedule_created", "schedule", s.id, {"name": s.name})
    ctx.db.commit()
    return _sch_view(ctx, s)


def _sch_or_404(ctx: Ctx, sid: int) -> Schedule:
    s = ctx.db.get(Schedule, sid)
    if s is None:
        raise HTTPException(404, "Расписание не найдено")
    return s


@router.put("/schedules/{sid}")
def update_schedule(sid: int, body: ScheduleIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    s = _sch_or_404(ctx, sid)
    try:
        _sch_apply(ctx, s, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Расписание с таким названием уже есть") from e
    _audit(ctx, "schedule_changed", "schedule", s.id, {"name": s.name})
    ctx.db.commit()
    return _sch_view(ctx, s)


@router.delete("/schedules/{sid}")
def delete_schedule(sid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    s = _sch_or_404(ctx, sid)
    _guard_delete(ctx, "schedule", s.id)
    _audit(ctx, "schedule_deleted", "schedule", s.id, {"name": s.name})
    ctx.db.delete(s)
    ctx.db.commit()
    return {"status": "deleted"}


@router.get("/schedules/{sid}/check")
def check_schedule(
    sid: int, at: datetime | None = None, ctx: Ctx = Depends(edit)
) -> dict[str, Any]:
    s = _sch_or_404(ctx, sid)
    when = at or clock.utcnow()
    if when.tzinfo is None:
        raise HTTPException(422, "Время нужно с часовым поясом, например 2026-10-05T09:30:00+05:00")
    return cf.schedule_state(ctx.db, s, when)


# ---- конференц-комнаты -----------------------------------------------------------------------


class RoomIn(BaseModel):
    number: str
    name: str
    pin: str | None = None
    moderator_pin: str | None = None
    max_participants: int = 20
    enabled: bool = True
    record: bool = False
    moderator_ids: list[int] = []

    _n = field_validator("number")(lambda cls, v: _number(v))
    _nm = field_validator("name")(lambda cls, v: _name(v))

    @field_validator("pin", "moderator_pin")
    @classmethod
    def _pin(cls, v: str | None) -> str | None:
        if not v:
            return None
        if not re.fullmatch(r"[0-9]{4,16}", v):
            raise ValueError("PIN: от 4 до 16 цифр")
        return v

    @field_validator("max_participants")
    @classmethod
    def _m(cls, v: int) -> int:
        if not 2 <= v <= 500:
            raise ValueError("Участников: от 2 до 500")
        return v


def _room_view(ctx: Ctx, r: ConferenceRoom) -> dict[str, Any]:
    return {
        "id": r.id,
        "number": r.number,
        "name": r.name,
        "pin": r.pin,
        "moderator_pin": r.moderator_pin,
        "max_participants": r.max_participants,
        "enabled": r.enabled,
        "record": r.record,
        "moderators": conference_service.moderators(ctx.db, r.id),
    }


def _fields(body: RoomIn) -> dict[str, Any]:
    return body.model_dump(exclude={"moderator_ids"})


def _set_moderators(ctx: Ctx, room_id: int, ids: list[int]) -> None:
    try:
        conference_service.set_moderators(ctx.db, room_id, ids)
    except conference_service.ConfError as e:
        ctx.db.rollback()
        raise HTTPException(e.status, str(e)) from e


view_rooms = require_any("routes.edit", "conferences.operate")  # просмотр и правка комнат


@router.get("/conference-rooms")
def list_rooms(ctx: Ctx = Depends(view_rooms)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(ConferenceRoom).order_by(ConferenceRoom.number))
    return [_room_view(ctx, r) for r in rows]


@router.post("/conference-rooms", status_code=201)
def create_room(body: RoomIn, ctx: Ctx = Depends(view_rooms)) -> dict[str, Any]:
    cf.check_new_number(ctx.db, body.number)
    r = ConferenceRoom(**_fields(body), updated_by=ctx.user.id)
    ctx.db.add(r)
    ctx.db.flush()
    _set_moderators(ctx, r.id, body.moderator_ids)
    _audit(ctx, "conference_room_created", "conference_room", r.id, {"number": r.number})
    ctx.db.commit()
    return _room_view(ctx, r)


def _room_or_404(ctx: Ctx, rid: int) -> ConferenceRoom:
    r = ctx.db.get(ConferenceRoom, rid)
    if r is None:
        raise HTTPException(404, "Комната не найдена")
    return r


@router.put("/conference-rooms/{rid}")
def update_room(rid: int, body: RoomIn, ctx: Ctx = Depends(view_rooms)) -> dict[str, Any]:
    r = _room_or_404(ctx, rid)
    cf.check_new_number(ctx.db, body.number, ("conference", r.id))
    for k, v in _fields(body).items():
        setattr(r, k, v)
    r.updated_by = ctx.user.id
    _set_moderators(ctx, r.id, body.moderator_ids)
    _audit(ctx, "conference_room_changed", "conference_room", r.id, {"number": r.number})
    ctx.db.commit()
    return _room_view(ctx, r)


@router.delete("/conference-rooms/{rid}")
def delete_room(rid: int, ctx: Ctx = Depends(view_rooms)) -> dict[str, str]:
    r = _room_or_404(ctx, rid)
    _guard_delete(ctx, "conference", r.id)
    _audit(ctx, "conference_room_deleted", "conference_room", r.id, {"number": r.number})
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "deleted"}


def count_rooms(ctx: Ctx) -> int:
    return ctx.db.scalar(select(func.count()).select_from(ConferenceRoom)) or 0
