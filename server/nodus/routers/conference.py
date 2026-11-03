"""Конференции: живой список участников, управление, группы участников."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy.exc import IntegrityError

from nodus import conference_service as cs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any
from nodus.models import ConferenceGroup, ConferenceRoom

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


@router.get("/conference-rooms/{rid}/live")
def live(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    room = _room(ctx, rid)
    people = _call(cs.live, room)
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
    n = _call(cs.control, room, "ConfbridgeKick", None)
    _audit(ctx, "conference_ended", "conference_room", room.id, {"number": room.number, "n": n})
    ctx.db.commit()
    return {"kicked": n}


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


@router.post("/conference-rooms/{rid}/call")
def call_one(rid: int, body: CallIn, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    """Перезвонить одному участнику в комнату."""
    room = _room(ctx, rid)
    res = _call(cs.invite_one, ctx.db, room, body.number.strip())
    _audit(ctx, "conference_member_called", "conference_room", room.id,
           {"number": body.number.strip(), **res})  # fmt: skip
    ctx.db.commit()
    return res


# ---- группы участников ---------------------------------------------------------------------


class GroupIn(BaseModel):
    name: str
    member_ids: list[int] = []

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
        cs.set_group_members(ctx.db, g.id, body.member_ids)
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
