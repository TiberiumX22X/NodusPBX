"""Конференции: живой список участников, управление, группы участников."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from nodus import auth_service, clock
from nodus import conference_planner as planner
from nodus import conference_service as cs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any
from nodus.models import (
    Cdr,
    ConferenceGroup,
    ConferenceLeg,
    ConferenceRoom,
    ConferenceRun,
    ConferenceSchedule,
    ConferenceTemplate,
    Extension,
    Recording,
)

router = APIRouter(prefix="/api", tags=["conference"])
edit = require_any("routes.edit", "conferences.operate")


def _audit(ctx: Ctx, action: str, obj_type: str, obj_id: int, details: dict[str, Any]) -> None:
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type=obj_type, object_id=obj_id,
                details=details, ip=ctx.ip)  # fmt: skip


def _room(ctx: Ctx, rid: int) -> ConferenceRoom:
    r = ctx.db.get(ConferenceRoom, rid)
    if r is None:
        raise HTTPException(404, "Комната не найдена")
    return r


def _call(fn: Any, *args: Any) -> Any:
    try:
        return fn(*args)
    except cs.ConfError as e:
        raise HTTPException(e.status, str(e)) from e


@contextmanager
def _guard(ctx: Ctx, rid: int):  # noqa: ANN201
    try:
        with planner.room_guard(ctx.db, rid):
            yield
    except cs.ConfError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/conference-rooms/{rid}/live")
def live(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    room = _room(ctx, rid)
    people = _call(cs.live, room)
    names = dict(
        ctx.db.execute(
            select(Extension.number, Extension.name).where(
                Extension.number.in_([p["number"] for p in people]), Extension.is_deleted.is_(False)
            )
        ).all()
    )
    for person in people:
        person["name"] = names.get(person["number"], person["name"])
    inside = {p["number"] for p in people}
    gone = cs.absent(ctx.db, room, inside)
    ctx.db.commit()  # absent закрывает записи неответивших
    return {"number": room.number, "participants": people, "absent": gone}


class ChannelIn(BaseModel):
    channel: str


class MuteIn(ChannelIn):
    muted: bool


@router.post("/conference-rooms/{rid}/kick")
def kick(rid: int, body: ChannelIn, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    room = _room(ctx, rid)
    n = _call(cs.control, room, "ConfbridgeKick", body.channel)
    _audit(ctx, "conference_kick", "conference_room", room.id, {"number": room.number})
    ctx.db.commit()
    return {"kicked": n}


@router.post("/conference-rooms/{rid}/mute")
def mute(rid: int, body: MuteIn, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    room = _room(ctx, rid)
    action = "ConfbridgeMute" if body.muted else "ConfbridgeUnmute"
    return {"changed": _call(cs.control, room, action, body.channel)}


@router.post("/conference-rooms/{rid}/end")
def end(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    """Закрыть конференцию: отключить всех."""
    room = _room(ctx, rid)
    with _guard(ctx, rid):
        people = _call(cs.live, room)
        _call(cs.stop_pending, ctx.db, room, people)
        n = _call(cs.control, room, "ConfbridgeKick", None)
    _audit(ctx, "conference_ended", "conference_room", room.id, {"number": room.number, "n": n})
    ctx.db.commit()
    return {"kicked": n}


@router.post("/conference-rooms/{rid}/cancel-invites")
def cancel_invites(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    room = _room(ctx, rid)
    with _guard(ctx, rid):
        n = _call(cs.stop_pending, ctx.db, room, _call(cs.live, room))
    _audit(ctx, "conference_invites_cancelled", "conference_room", rid, {"cancelled": n})
    ctx.db.commit()
    return {"cancelled": n}


@router.post("/conference-rooms/{rid}/mute-audience")
def mute_audience(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    room = _room(ctx, rid)
    changed = 0
    failed = 0
    for person in _call(cs.live, room):
        if person["moderator"] or person["muted"]:
            continue
        try:
            changed += cs.control(room, "ConfbridgeMute", person["channel"])
        except cs.ConfError:
            failed += 1
    _audit(
        ctx,
        "conference_audience_muted",
        "conference_room",
        rid,
        {"changed": changed, "failed": failed},
    )
    ctx.db.commit()
    return {"changed": changed, "failed": failed}


class StartModesIn(BaseModel):
    member_ids: list[int] = Field(default_factory=list, max_length=500)
    muted_member_ids: list[int] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def _modes(self) -> StartModesIn:
        if not set(self.muted_member_ids) <= set(self.member_ids):
            raise ValueError("Начальный микрофон задаётся только выбранным участникам")
        if "muted_member_ids" in self.model_fields_set:
            self.muted_member_ids = sorted(set(self.muted_member_ids))
        return self


class MembersIn(StartModesIn):
    @field_validator("member_ids")
    @classmethod
    def _ids(cls, value: list[int]) -> list[int]:
        if not value or len(value) > 500 or any(i <= 0 for i in value):
            raise ValueError("Выберите от 1 до 500 участников")
        return sorted(set(value))


@router.post("/conference-rooms/{rid}/invite-members")
def invite_members(rid: int, body: MembersIn, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    from nodus.conference_planner import members

    room = _room(ctx, rid)
    result = _call(
        cs.invite_members,
        ctx.db,
        room,
        _call(members, ctx.db, body.member_ids, body.muted_member_ids),
    )
    _audit(ctx, "conference_members_called", "conference_room", rid, result)
    ctx.db.commit()
    return result


@router.post("/conference-rooms/{rid}/retry")
def retry(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    from sqlalchemy import select

    from nodus.models import Extension

    room = _room(ctx, rid)
    inside = {p["number"] for p in _call(cs.live, room)}
    absent = cs.absent(ctx.db, room, inside)
    numbers = {
        a["number"]
        for a in absent
        if a["status"]
        not in ("вызов идёт", "вышел из комнаты", "не в сети", "отклонил", "rejected")
    }
    ext = list(
        ctx.db.scalars(
            select(Extension).where(
                Extension.number.in_(numbers),
                Extension.is_deleted.is_(False),
                Extension.status == "active",
            )
        )
    )
    modes = cs.previous_modes(ctx.db, room)
    result = _call(
        cs.invite_members,
        ctx.db,
        room,
        [
            {
                "id": e.id,
                "number": e.number,
                "name": e.name,
                "start_muted": modes.get(e.number, False),
            }
            for e in ext
        ],
        "Повторный вызов неответивших",
        "retry",
    )
    _audit(ctx, "conference_retry", "conference_room", rid, result)
    ctx.db.commit()
    return result


class InviteIn(BaseModel):
    group_id: int


@router.post("/conference-rooms/{rid}/invite")
def invite(rid: int, body: InviteIn, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    room = _room(ctx, rid)
    if ctx.db.get(ConferenceGroup, body.group_id) is None:
        raise HTTPException(404, "Группа не найдена")
    res = _call(cs.invite_group, ctx.db, room, body.group_id)
    _audit(ctx, "conference_group_called", "conference_room", room.id,
           {"group_id": body.group_id, **res})  # fmt: skip
    ctx.db.commit()
    return res


class CallIn(BaseModel):
    number: str
    start_muted: bool | None = None


@router.post("/conference-rooms/{rid}/call")
def call_one(rid: int, body: CallIn, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    """Перезвонить одному участнику в комнату."""
    room = _room(ctx, rid)
    res = _call(cs.invite_one, ctx.db, room, body.number.strip(), body.start_muted)
    _audit(ctx, "conference_member_called", "conference_room", room.id,
           {"number": body.number.strip(), **res})  # fmt: skip
    ctx.db.commit()
    return res


# ---- группы участников ---------------------------------------------------------------------


class GroupIn(StartModesIn):
    name: str

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v


def _view(ctx: Ctx, g: ConferenceGroup) -> dict[str, Any]:
    return {"id": g.id, "name": g.name, "members": cs.group_members(ctx.db, g.id)}


@router.get("/conference-groups")
def list_groups(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [_view(ctx, g) for g in cs.group_names(ctx.db)]


def _save(ctx: Ctx, g: ConferenceGroup, body: GroupIn) -> None:
    g.name = body.name
    try:
        ctx.db.add(g)
        ctx.db.flush()
        cs.set_group_members(
            ctx.db,
            g.id,
            body.member_ids,
            body.muted_member_ids if "muted_member_ids" in body.model_fields_set else None,
        )
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Группа с таким названием уже есть") from e
    except cs.ConfError as e:
        ctx.db.rollback()
        raise HTTPException(e.status, str(e)) from e


@router.post("/conference-groups", status_code=201)
def create_group(body: GroupIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    g = ConferenceGroup(name=body.name)
    _save(ctx, g, body)
    _audit(ctx, "conference_group_created", "conference_group", g.id, {"name": g.name})
    ctx.db.commit()
    return _view(ctx, g)


def _group(ctx: Ctx, gid: int) -> ConferenceGroup:
    g = ctx.db.get(ConferenceGroup, gid)
    if g is None:
        raise HTTPException(404, "Группа не найдена")
    return g


@router.put("/conference-groups/{gid}")
def update_group(gid: int, body: GroupIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    g = _group(ctx, gid)
    _save(ctx, g, body)
    _audit(ctx, "conference_group_changed", "conference_group", g.id, {"name": g.name})
    ctx.db.commit()
    return _view(ctx, g)


@router.delete("/conference-groups/{gid}")
def delete_group(gid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    g = _group(ctx, gid)
    _audit(ctx, "conference_group_deleted", "conference_group", g.id, {"name": g.name})
    ctx.db.delete(g)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- единое рабочее место, шаблоны, расписание, история ---------------------------------


@router.get("/conference-directory")
def directory(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        {"id": e.id, "number": e.number, "name": e.name}
        for e in ctx.db.scalars(
            select(Extension)
            .where(Extension.is_deleted.is_(False), Extension.status == "active")
            .order_by(Extension.number)
        )
    ]


class TemplateIn(MembersIn):
    name: str
    room_id: int

    _name = field_validator("name")(GroupIn._name.__func__)


def _template(ctx: Ctx, tid: int) -> ConferenceTemplate:
    row = ctx.db.get(ConferenceTemplate, tid)
    if row is None:
        raise HTTPException(404, "Шаблон не найден")
    return row


def _template_view(row: ConferenceTemplate) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "room_id": row.room_id,
        "member_ids": row.member_ids,
        "muted_member_ids": row.muted_member_ids,
    }


@router.get("/conference-templates")
def templates(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        _template_view(t)
        for t in ctx.db.scalars(
            select(ConferenceTemplate).order_by(ConferenceTemplate.name, ConferenceTemplate.id)
        )
    ]


def _save_template(ctx: Ctx, row: ConferenceTemplate, body: TemplateIn) -> dict[str, Any]:
    _room(ctx, body.room_id)
    _call(planner.members, ctx.db, body.member_ids)
    row.name, row.room_id, row.member_ids = body.name, body.room_id, body.member_ids
    row.muted_member_ids = (
        body.muted_member_ids
        if "muted_member_ids" in body.model_fields_set
        else [i for i in (row.muted_member_ids or []) if i in body.member_ids]
    )
    ctx.db.add(row)
    ctx.db.flush()
    _audit(ctx, "conference_template_saved", "conference_template", row.id, {"name": row.name})
    ctx.db.commit()
    return _template_view(row)


@router.post("/conference-templates", status_code=201)
def create_template(body: TemplateIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return _save_template(ctx, ConferenceTemplate(), body)


@router.put("/conference-templates/{tid}")
def update_template(tid: int, body: TemplateIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return _save_template(ctx, _template(ctx, tid), body)


@router.delete("/conference-templates/{tid}")
def delete_template(tid: int, ctx: Ctx = Depends(edit)) -> dict[str, bool]:
    ctx.db.delete(_template(ctx, tid))
    _audit(ctx, "conference_template_deleted", "conference_template", tid, {})
    ctx.db.commit()
    return {"ok": True}


@router.post("/conference-templates/{tid}/start")
def start_template(tid: int, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    result = _call(planner.run_template, ctx.db, _template(ctx, tid))
    _audit(ctx, "conference_template_started", "conference_template", tid, result)
    ctx.db.commit()
    return result


class ScheduleIn(BaseModel):
    template_id: int
    next_run_at: datetime
    recurrence: str = "once"
    timezone: str
    enabled: bool = True

    @model_validator(mode="after")
    def _aware(self) -> ScheduleIn:
        value = self.next_run_at
        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo(self.timezone))
            from datetime import UTC

            if (
                value.astimezone(UTC).astimezone(value.tzinfo).replace(tzinfo=None)
                != self.next_run_at
            ):
                raise ValueError("Это местное время не существует из-за перевода часов")
        if value <= clock.utcnow():
            raise ValueError("Выберите будущее время")
        self.next_run_at = value
        return self

    @field_validator("recurrence")
    @classmethod
    def _repeat(cls, value: str) -> str:
        if value not in ("once", "daily", "weekly"):
            raise ValueError("Повтор: однократно, ежедневно или еженедельно")
        return value

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Неизвестный часовой пояс") from exc
        return value


def _schedule_view(row: ConferenceSchedule) -> dict[str, Any]:
    return {
        "id": row.id,
        "template_id": row.template_id,
        "next_run_at": row.next_run_at,
        "timezone": row.timezone,
        "recurrence": row.recurrence,
        "enabled": row.enabled,
        "last_note": row.last_note,
    }


@router.get("/conference-schedules")
def schedules(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        _schedule_view(s)
        for s in ctx.db.scalars(select(ConferenceSchedule).order_by(ConferenceSchedule.next_run_at))
    ]


def _save_schedule(ctx: Ctx, row: ConferenceSchedule, body: ScheduleIn) -> dict[str, Any]:
    template = _template(ctx, body.template_id)
    if template.room_id is None:
        raise HTTPException(409, "Сначала выберите комнату шаблона")
    _call(planner.members, ctx.db, template.member_ids)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    ctx.db.add(row)
    ctx.db.flush()
    _audit(ctx, "conference_schedule_saved", "conference_schedule", row.id, {})
    ctx.db.commit()
    return _schedule_view(row)


@router.post("/conference-schedules", status_code=201)
def create_schedule(body: ScheduleIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return _save_schedule(ctx, ConferenceSchedule(), body)


def _schedule(ctx: Ctx, sid: int) -> ConferenceSchedule:
    row = ctx.db.get(ConferenceSchedule, sid)
    if row is None:
        raise HTTPException(404, "Расписание не найдено")
    return row


@router.put("/conference-schedules/{sid}")
def update_schedule(sid: int, body: ScheduleIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    # Та же блокировка, что у worker: изменение/удаление не теряет уже выполненную отметку.
    ctx.db.execute(select(ConferenceSchedule).where(ConferenceSchedule.id == sid).with_for_update())
    return _save_schedule(ctx, _schedule(ctx, sid), body)


@router.delete("/conference-schedules/{sid}")
def delete_schedule(sid: int, ctx: Ctx = Depends(edit)) -> dict[str, bool]:
    ctx.db.execute(select(ConferenceSchedule).where(ConferenceSchedule.id == sid).with_for_update())
    ctx.db.delete(_schedule(ctx, sid))
    _audit(ctx, "conference_schedule_deleted", "conference_schedule", sid, {})
    ctx.db.commit()
    return {"ok": True}


@router.get("/conference-history")
def history(
    room_id: int | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    ctx: Ctx = Depends(edit),
) -> dict[str, Any]:
    query = select(ConferenceRun)
    if room_id is not None:
        query = query.where(ConferenceRun.room_id == room_id)
    total = ctx.db.scalar(select(func.count()).select_from(query.subquery()))
    runs = list(
        ctx.db.scalars(
            query.order_by(ConferenceRun.started_at.desc(), ConferenceRun.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    legs = ctx.db.execute(
        select(ConferenceLeg.run_id, Cdr)
        .join(Cdr, Cdr.id == ConferenceLeg.cdr_id)
        .where(ConferenceLeg.run_id.in_([r.id for r in runs]))
        .order_by(Cdr.id)
    ).all()
    permissions = set(auth_service.permission_codes(ctx.db, ctx.user))
    if ctx.token:
        permissions &= set(ctx.token.permissions)
    can_listen = "recordings.listen" in permissions
    recordings = {}
    if can_listen:
        recordings = dict(
            ctx.db.execute(
                select(Recording.cdr_id, Recording.id).where(
                    Recording.cdr_id.in_([c.id for _, c in legs]), Recording.deleted_at.is_(None)
                )
            ).all()
        )
    by_run: dict[int, list[dict[str, Any]]] = {}
    for run_id, c in legs:
        by_run.setdefault(run_id, []).append(
            {
                "id": c.id,
                "caller": c.caller,
                "callee": c.callee,
                "started_at": c.started_at,
                "answered_at": c.answered_at,
                "ended_at": c.ended_at,
                "disposition": c.disposition,
                "billsec": c.billsec,
                "reason": c.reason,
                "recording_id": recordings.get(c.id),
            }
        )
    return {
        "total": total,
        "items": [
            {
                "id": r.id,
                "room_id": r.room_id,
                "room_number": r.room_number,
                "room_name": r.room_name,
                "title": r.title,
                "source": r.source,
                "started_at": r.started_at,
                "state": r.state,
                "note": r.note,
                "calls": by_run.get(r.id, []),
            }
            for r in runs
        ],
    }
