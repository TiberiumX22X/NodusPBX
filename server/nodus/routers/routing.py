"""Транки, входящие и исходящие маршруты, проверка маршрута."""

from __future__ import annotations

import ipaddress
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from nodus import callflow_service as cf
from nodus import clock
from nodus import routing_service as rs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.events_service import trunk_event
from nodus.models import (
    CallQueue,
    ConferenceRoom,
    Extension,
    Group,
    InboundRoute,
    IvrMenu,
    OutboundRoute,
    RingGroup,
    Schedule,
    Trunk,
)
from nodus.security import encrypt
from nodus.trunk_probe import probe

router = APIRouter(prefix="/api", tags=["routing"])
edit = require_permission("routes.edit")

HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,253}[A-Za-z0-9])?$")
CODEC_RE = re.compile(r"^[a-z0-9_]{2,16}$")
DIGITS = re.compile(r"^[0-9]{1,32}$")
TRANSPORTS = ("udp", "tcp", "tls")


# ---- транки --------------------------------------------------------------------------------


class TrunkIn(BaseModel):
    name: str
    description: str | None = None
    host: str
    port: int = 5060
    transport: str = "udp"
    codecs: list[str] = []
    max_channels: int = 30
    auth_user: str | None = None
    auth_password: str | None = None  # None — не менять, "" — убрать
    register_on_provider: bool = Field(False, alias="register")
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v

    @field_validator("host")
    @classmethod
    def _host(cls, v: str) -> str:
        v = v.strip()
        try:
            ipaddress.ip_address(v)
        except ValueError:
            if not HOST_RE.match(v):
                raise ValueError("Адрес: IP или имя узла") from None
        return v

    @field_validator("port")
    @classmethod
    def _port(cls, v: int) -> int:
        if not 1 <= v <= 65535:
            raise ValueError("Порт: от 1 до 65535")
        return v

    @field_validator("transport")
    @classmethod
    def _tr(cls, v: str) -> str:
        if v not in TRANSPORTS:
            raise ValueError("Транспорт: udp, tcp или tls")
        return v

    @field_validator("codecs")
    @classmethod
    def _codecs(cls, v: list[str]) -> list[str]:
        out = [c.strip().lower() for c in v if c.strip()]
        if any(not CODEC_RE.match(c) for c in out):
            raise ValueError("Кодеки: латинские имена, например alaw, ulaw")
        return list(dict.fromkeys(out))

    @field_validator("max_channels")
    @classmethod
    def _ch(cls, v: int) -> int:
        if not 1 <= v <= 10000:
            raise ValueError("Каналов: от 1 до 10000")
        return v


def _trunk_view(t: Trunk) -> dict[str, Any]:
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "host": t.host,
        "port": t.port,
        "transport": t.transport,
        "codecs": t.codecs or [],
        "max_channels": t.max_channels,
        "auth_user": t.auth_user,
        "has_password": bool(t.auth_password_encrypted),
        "register": t.register,
        "enabled": t.enabled,
        "last_check_at": t.last_check_at.isoformat() if t.last_check_at else None,
        "last_check_ok": t.last_check_ok,
        "last_check_note": t.last_check_note,
    }


def _trunk_or_404(ctx: Ctx, tid: int) -> Trunk:
    t = ctx.db.get(Trunk, tid)
    if t is None or t.is_deleted:
        raise HTTPException(404, "Транк не найден")
    return t


def _apply_trunk(t: Trunk, body: TrunkIn) -> None:
    t.name, t.description, t.host, t.port = body.name, body.description, body.host, body.port
    t.transport, t.codecs, t.max_channels = body.transport, body.codecs, body.max_channels
    t.auth_user, t.register, t.enabled = (
        body.auth_user or None,
        body.register_on_provider,
        body.enabled,
    )
    if body.auth_password is not None:
        t.auth_password_encrypted = encrypt(body.auth_password) if body.auth_password else None


@router.get("/trunks")
def list_trunks(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(Trunk).where(Trunk.is_deleted.is_(False)).order_by(Trunk.name))
    return [_trunk_view(t) for t in rows]


@router.post("/trunks", status_code=201)
def create_trunk(body: TrunkIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    t = Trunk(name=body.name, host=body.host, updated_by=ctx.user.id)
    _apply_trunk(t, body)
    ctx.db.add(t)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Транк с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "trunk_created",
        user_id=ctx.user.id,
        object_type="trunk",
        object_id=t.id,
        details={"name": t.name, "host": t.host},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _trunk_view(t)


@router.put("/trunks/{tid}")
def update_trunk(tid: int, body: TrunkIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    t = _trunk_or_404(ctx, tid)
    _apply_trunk(t, body)
    t.updated_by = ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Транк с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "trunk_changed",
        user_id=ctx.user.id,
        object_type="trunk",
        object_id=t.id,
        details={"name": t.name, "password_changed": body.auth_password is not None},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _trunk_view(t)


def _trunk_usage(ctx: Ctx, tid: int) -> int:
    inbound = ctx.db.scalar(
        select(func.count()).select_from(InboundRoute).where(InboundRoute.trunk_id == tid)
    )
    outbound = ctx.db.scalar(
        select(func.count())
        .select_from(OutboundRoute)
        .where(or_(OutboundRoute.trunk_id == tid, OutboundRoute.backup_trunk_id == tid))
    )
    return inbound + outbound


@router.delete("/trunks/{tid}")
def delete_trunk(tid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    t = _trunk_or_404(ctx, tid)
    if _trunk_usage(ctx, tid):
        raise HTTPException(409, "Транк используется в маршрутах: сначала измените или удалите их")
    t.is_deleted = True
    t.deleted_at = clock.utcnow()
    t.updated_by = ctx.user.id
    write_audit(
        ctx.db,
        "trunk_deleted",
        user_id=ctx.user.id,
        object_type="trunk",
        object_id=t.id,
        details={"name": t.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"status": "deleted"}


@router.post("/trunks/{tid}/check")
def check_trunk(tid: int, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    t = _trunk_or_404(ctx, tid)
    ok, note = probe(t.host, t.port, t.transport)
    t.last_check_at, t.last_check_ok, t.last_check_note = clock.utcnow(), ok, note[:255]
    trunk_event(ctx.db, t, ok, note)
    write_audit(
        ctx.db,
        "trunk_checked",
        user_id=ctx.user.id,
        object_type="trunk",
        object_id=t.id,
        details={"ok": ok, "note": note},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _trunk_view(t)


# ---- входящие маршруты ---------------------------------------------------------------------


class InboundIn(BaseModel):
    pattern: str
    trunk_id: int | None = None
    dest_type: str
    extension_id: int | None = None
    group_id: int | None = None
    dest_id: int | None = None
    enabled: bool = True
    comment: str | None = None

    @field_validator("pattern")
    @classmethod
    def _p(cls, v: str) -> str:
        v = v.strip().upper()
        if not rs.PATTERN_RE.match(v):
            raise ValueError("Номер или маска: цифры и X (любая цифра), до 32 знаков")
        return v

    @field_validator("dest_type")
    @classmethod
    def _d(cls, v: str) -> str:
        if v not in ("extension", "group", "ring_group", "schedule", "conference", "queue", "ivr"):
            raise ValueError(
                "Назначение: extension, group, ring_group, schedule, conference, queue или ivr"
            )
        return v


def _inbound_view(ctx: Ctx, r: InboundRoute) -> dict[str, Any]:
    ext = ctx.db.get(Extension, r.extension_id) if r.extension_id else None
    grp = ctx.db.get(Group, r.group_id) if r.group_id else None
    trunk = ctx.db.get(Trunk, r.trunk_id) if r.trunk_id else None
    if ext:
        dest = f"{ext.number} {ext.name}"
    elif r.dest_type == "group":
        dest = f"Группа «{grp.name}»" if grp else "—"
    elif r.dest_type == "schedule":
        sch = ctx.db.get(Schedule, r.dest_id)
        dest = f"Расписание «{sch.name}»" if sch else "—"
    else:
        dest = cf.dest_label(ctx.db, r.dest_type, r.dest_id)
        if r.dest_type == "ring_group":
            dest = f"Группа вызова {dest}"
        elif r.dest_type == "queue":
            dest = f"Очередь {dest}"
        elif r.dest_type == "ivr":
            dest = f"Меню IVR {dest}"
        else:
            dest = f"Конференция {dest}"
    return {
        "id": r.id,
        "position": r.position,
        "pattern": r.pattern,
        "trunk_id": r.trunk_id,
        "trunk": trunk.name if trunk else None,
        "dest_type": r.dest_type,
        "extension_id": r.extension_id,
        "group_id": r.group_id,
        "dest_id": r.dest_id,
        "destination": dest,
        "kind": "mask" if "X" in r.pattern else "number",
        "enabled": r.enabled,
        "comment": r.comment,
    }


def _check_inbound(ctx: Ctx, body: InboundIn) -> None:
    db = ctx.db
    if body.trunk_id is not None:
        t = db.get(Trunk, body.trunk_id)
        if t is None or t.is_deleted:
            raise HTTPException(422, "Нет такого транка")
    if body.dest_type in ("ring_group", "schedule", "conference", "queue", "ivr"):
        model = {"ring_group": RingGroup, "schedule": Schedule, "conference": ConferenceRoom,
                 "queue": CallQueue, "ivr": IvrMenu}[body.dest_type]  # fmt: skip
        if not body.dest_id or db.get(model, body.dest_id) is None:
            raise HTTPException(422, "Выберите существующее назначение")
        body.extension_id = body.group_id = None
        return
    body.dest_id = None
    if body.dest_type == "extension":
        ext = db.get(Extension, body.extension_id) if body.extension_id else None
        if ext is None or ext.is_deleted:
            raise HTTPException(422, "Выберите существующий добавочный")
        body.group_id = None
    else:
        grp = db.get(Group, body.group_id) if body.group_id else None
        if grp is None or grp.kind != "division":
            raise HTTPException(422, "Выберите существующую группу")
        body.extension_id = None


@router.get("/inbound-routes")
def list_inbound(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(InboundRoute).order_by(InboundRoute.position, InboundRoute.id))
    return [_inbound_view(ctx, r) for r in rows]


@router.post("/inbound-routes", status_code=201)
def create_inbound(body: InboundIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _check_inbound(ctx, body)
    last = ctx.db.scalar(select(func.max(InboundRoute.position))) or 0
    r = InboundRoute(**body.model_dump(), position=last + 1, updated_by=ctx.user.id)
    ctx.db.add(r)
    ctx.db.flush()
    write_audit(
        ctx.db,
        "inbound_route_created",
        user_id=ctx.user.id,
        object_type="inbound_route",
        object_id=r.id,
        details={"pattern": r.pattern},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _inbound_view(ctx, r)


class OrderIn(BaseModel):
    ids: list[int]


@router.put("/inbound-routes-order")
def order_inbound(body: OrderIn, ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    """Порядок проверки: первое совпавшее правило срабатывает. Передаётся полный список."""
    rows = {r.id: r for r in ctx.db.scalars(select(InboundRoute))}
    if sorted(body.ids) != sorted(rows):
        raise HTTPException(422, "Нужен полный список маршрутов")
    for pos, rid in enumerate(body.ids, start=1):
        rows[rid].position = pos
    write_audit(ctx.db, "inbound_routes_reordered", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return list_inbound(ctx)


def _inbound_or_404(ctx: Ctx, rid: int) -> InboundRoute:
    r = ctx.db.get(InboundRoute, rid)
    if r is None:
        raise HTTPException(404, "Маршрут не найден")
    return r


@router.put("/inbound-routes/{rid}")
def update_inbound(rid: int, body: InboundIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    r = _inbound_or_404(ctx, rid)
    _check_inbound(ctx, body)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    r.updated_by = ctx.user.id
    write_audit(
        ctx.db,
        "inbound_route_changed",
        user_id=ctx.user.id,
        object_type="inbound_route",
        object_id=r.id,
        details={"pattern": r.pattern},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _inbound_view(ctx, r)


@router.delete("/inbound-routes/{rid}")
def delete_inbound(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    r = _inbound_or_404(ctx, rid)
    write_audit(
        ctx.db,
        "inbound_route_deleted",
        user_id=ctx.user.id,
        object_type="inbound_route",
        object_id=r.id,
        details={"pattern": r.pattern},
        ip=ctx.ip,
    )
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- исходящие маршруты --------------------------------------------------------------------


class OutboundIn(BaseModel):
    prefix: str
    strip_digits: int = 0
    add_prefix: str = ""
    trunk_id: int
    backup_trunk_id: int | None = None
    enabled: bool = True
    comment: str | None = None

    @field_validator("prefix")
    @classmethod
    def _p(cls, v: str) -> str:
        v = v.strip()
        if not DIGITS.match(v):
            raise ValueError("Префикс: только цифры, до 32 знаков")
        return v

    @field_validator("add_prefix")
    @classmethod
    def _a(cls, v: str) -> str:
        v = v.strip()
        if v and not DIGITS.match(v):
            raise ValueError("Добавляемые цифры: только цифры")
        return v

    @field_validator("strip_digits")
    @classmethod
    def _s(cls, v: int) -> int:
        if not 0 <= v <= 32:
            raise ValueError("Убрать цифр: от 0 до 32")
        return v


def _outbound_view(ctx: Ctx, r: OutboundRoute) -> dict[str, Any]:
    direction = ns_direction(ctx, r.prefix)
    return {
        "id": r.id,
        "prefix": r.prefix,
        "strip_digits": r.strip_digits,
        "add_prefix": r.add_prefix,
        "trunk_id": r.trunk_id,
        "trunk": _tname(ctx, r.trunk_id),
        "backup_trunk_id": r.backup_trunk_id,
        "backup_trunk": _tname(ctx, r.backup_trunk_id),
        "direction": direction,
        "enabled": r.enabled,
        "comment": r.comment,
    }


def _tname(ctx: Ctx, tid: int | None) -> str | None:
    t = ctx.db.get(Trunk, tid) if tid else None
    return t.name if t else None


def ns_direction(ctx: Ctx, prefix: str) -> str | None:
    from nodus import numbering_service as ns

    d = ns.classify(ctx.db, prefix)
    return d.name if d else None


def _check_outbound(ctx: Ctx, body: OutboundIn) -> None:
    if body.strip_digits > len(body.prefix):
        raise HTTPException(422, "Нельзя убрать больше цифр, чем в префиксе")
    for tid in (body.trunk_id, body.backup_trunk_id):
        if tid is None:
            continue
        t = ctx.db.get(Trunk, tid)
        if t is None or t.is_deleted:
            raise HTTPException(422, "Нет такого транка")
    if body.backup_trunk_id == body.trunk_id:
        raise HTTPException(422, "Резервный транк должен отличаться от основного")


@router.get("/outbound-routes")
def list_outbound(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(OutboundRoute).order_by(OutboundRoute.prefix))
    return [_outbound_view(ctx, r) for r in rows]


@router.post("/outbound-routes", status_code=201)
def create_outbound(body: OutboundIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _check_outbound(ctx, body)
    r = OutboundRoute(**body.model_dump(), updated_by=ctx.user.id)
    ctx.db.add(r)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Маршрут с таким префиксом уже есть") from e
    write_audit(
        ctx.db,
        "outbound_route_created",
        user_id=ctx.user.id,
        object_type="outbound_route",
        object_id=r.id,
        details={"prefix": r.prefix},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _outbound_view(ctx, r)


def _outbound_or_404(ctx: Ctx, rid: int) -> OutboundRoute:
    r = ctx.db.get(OutboundRoute, rid)
    if r is None:
        raise HTTPException(404, "Маршрут не найден")
    return r


@router.put("/outbound-routes/{rid}")
def update_outbound(rid: int, body: OutboundIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    r = _outbound_or_404(ctx, rid)
    _check_outbound(ctx, body)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    r.updated_by = ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Маршрут с таким префиксом уже есть") from e
    write_audit(
        ctx.db,
        "outbound_route_changed",
        user_id=ctx.user.id,
        object_type="outbound_route",
        object_id=r.id,
        details={"prefix": r.prefix},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _outbound_view(ctx, r)


@router.delete("/outbound-routes/{rid}")
def delete_outbound(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    r = _outbound_or_404(ctx, rid)
    write_audit(
        ctx.db,
        "outbound_route_deleted",
        user_id=ctx.user.id,
        object_type="outbound_route",
        object_id=r.id,
        details={"prefix": r.prefix},
        ip=ctx.ip,
    )
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- проверка маршрута ---------------------------------------------------------------------


@router.get("/routes/check-outbound")
def check_outbound(
    caller: str = Query(...), dialled: str = Query(...), ctx: Ctx = Depends(edit)
) -> dict[str, Any]:
    if not DIGITS.match(caller) or not DIGITS.match(dialled):
        raise HTTPException(422, "Номера: только цифры")
    return rs.resolve_outbound(ctx.db, caller, dialled)


@router.get("/routes/check-inbound")
def check_inbound(
    number: str = Query(...), trunk_id: int | None = Query(None), ctx: Ctx = Depends(edit)
) -> dict[str, Any]:
    if not DIGITS.match(number):
        raise HTTPException(422, "Номер: только цифры")
    r = rs.match_inbound(ctx.db, trunk_id, number)
    if r is None:
        return {"matched": False, "note": "Ни одно правило не подошло"}
    view = _inbound_view(ctx, r)
    return {
        "matched": True,
        "pattern": r.pattern,
        "destination": view["destination"],
        "route_id": r.id,
    }
