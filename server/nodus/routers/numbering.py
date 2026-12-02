"""Номерной план: диапазоны, направления набора, профили прав, исключения, проверка набора."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from nodus import numbering_service as ns
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import (
    DialDirection,
    DialProfile,
    DialRule,
    Extension,
    Group,
    NumberRange,
)

router = APIRouter(prefix="/api", tags=["numbering"])
edit = require_permission("extensions.edit")

DIGITS = re.compile(r"^[0-9]{1,32}$")


def _digits(v: str, what: str) -> str:
    v = v.strip()
    if not DIGITS.match(v):
        raise ValueError(f"{what}: только цифры, до 32 знаков")
    return v


# ---- диапазоны -----------------------------------------------------------------------------


class RangeIn(BaseModel):
    range_start: str
    range_end: str
    purpose: str | None = None
    comment: str | None = None

    @field_validator("range_start")
    @classmethod
    def _s(cls, v: str) -> str:
        return _digits(v, "Начало диапазона")

    @field_validator("range_end")
    @classmethod
    def _e(cls, v: str) -> str:
        return _digits(v, "Конец диапазона")


def _range_or_404(ctx: Ctx, rid: int) -> NumberRange:
    r = ctx.db.get(NumberRange, rid)
    if r is None:
        raise HTTPException(404, "Диапазон не найден")
    return r


def _check_range(ctx: Ctx, body: RangeIn, skip_id: int | None) -> None:
    if len(body.range_start) != len(body.range_end):
        raise HTTPException(422, "Начало и конец диапазона должны быть одной длины")
    if body.range_start > body.range_end:
        raise HTTPException(422, "Начало диапазона больше конца")
    if ns.ranges_overlap(ctx.db, body.range_start, body.range_end, skip_id=skip_id):
        raise HTTPException(409, "Диапазон пересекается с существующим")


def _orphans(ctx: Ctx, start: str, end: str, rid: int) -> list[str]:
    """Номера в диапазоне, которые без него окажутся вне плана."""
    return [
        n
        for n in ns.alive_numbers_in(ctx.db, start, end)
        if not ns.in_any_range(ctx.db, n, skip_range_id=rid)
    ]


@router.get("/ranges")
def list_ranges(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(NumberRange).order_by(NumberRange.range_start))
    return [ns.range_view(ctx.db, r) for r in rows]


@router.post("/ranges", status_code=201)
def create_range(body: RangeIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _check_range(ctx, body, None)
    r = NumberRange(
        range_start=body.range_start,
        range_end=body.range_end,
        purpose=body.purpose,
        comment=body.comment,
        updated_by=ctx.user.id,
    )
    ctx.db.add(r)
    ctx.db.flush()
    write_audit(
        ctx.db,
        "range_created",
        user_id=ctx.user.id,
        object_type="range",
        object_id=r.id,
        details={"start": r.range_start, "end": r.range_end},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return ns.range_view(ctx.db, r)


@router.put("/ranges/{rid}")
def update_range(rid: int, body: RangeIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    r = _range_or_404(ctx, rid)
    _check_range(ctx, body, rid)
    old_numbers = ns.alive_numbers_in(ctx.db, r.range_start, r.range_end)
    r.range_start, r.range_end = body.range_start, body.range_end
    ctx.db.flush()
    lost = [n for n in old_numbers if not ns.in_any_range(ctx.db, n)]
    if lost:
        ctx.db.rollback()
        raise HTTPException(
            409, f"В диапазоне есть добавочные, которые окажутся вне плана: {', '.join(lost[:5])}"
        )
    r.purpose, r.comment, r.updated_by = body.purpose, body.comment, ctx.user.id
    write_audit(
        ctx.db,
        "range_changed",
        user_id=ctx.user.id,
        object_type="range",
        object_id=r.id,
        details={"start": r.range_start, "end": r.range_end},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return ns.range_view(ctx.db, r)


@router.delete("/ranges/{rid}")
def delete_range(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    r = _range_or_404(ctx, rid)
    lost = _orphans(ctx, r.range_start, r.range_end, rid)
    if lost:
        raise HTTPException(409, f"В диапазоне есть добавочные: {', '.join(lost[:5])}")
    write_audit(
        ctx.db,
        "range_deleted",
        user_id=ctx.user.id,
        object_type="range",
        object_id=r.id,
        details={"start": r.range_start, "end": r.range_end},
        ip=ctx.ip,
    )
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- направления набора --------------------------------------------------------------------


class DirectionIn(BaseModel):
    name: str
    prefixes: list[str] = []
    sort_order: int = 0

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 64:
            raise ValueError("Название: от 1 до 64 знаков")
        return v

    @field_validator("prefixes")
    @classmethod
    def _p(cls, v: list[str]) -> list[str]:
        out = [_digits(x, "Префикс") for x in v if x.strip()]
        return sorted(set(out))


def _dir_view(d: DialDirection) -> dict[str, Any]:
    return {
        "id": d.id,
        "name": d.name,
        "kind": d.kind,
        "prefixes": d.prefixes or [],
        "sort_order": d.sort_order,
    }


@router.get("/directions")
def list_directions(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(
        select(DialDirection).order_by(DialDirection.sort_order, DialDirection.id)
    )
    return [_dir_view(d) for d in rows]


@router.post("/directions", status_code=201)
def create_direction(body: DirectionIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    _check_prefixes(ctx, body.prefixes)
    d = DialDirection(
        name=body.name,
        kind="prefix",
        prefixes=body.prefixes,
        sort_order=body.sort_order,
        updated_by=ctx.user.id,
    )
    ctx.db.add(d)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Направление с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "direction_created",
        user_id=ctx.user.id,
        object_type="direction",
        object_id=d.id,
        details={"name": d.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _dir_view(d)


@router.put("/directions/{did}")
def update_direction(did: int, body: DirectionIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    _check_prefixes(ctx, body.prefixes, did)
    d = ctx.db.get(DialDirection, did)
    if d is None:
        raise HTTPException(404, "Направление не найдено")
    if d.kind == "internal" and body.prefixes:
        raise HTTPException(
            422, "У внутреннего направления нет префиксов: оно определяется диапазонами"
        )
    d.name, d.prefixes, d.sort_order, d.updated_by = (
        body.name,
        body.prefixes,
        body.sort_order,
        ctx.user.id,
    )
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Направление с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "direction_changed",
        user_id=ctx.user.id,
        object_type="direction",
        object_id=d.id,
        details={"name": d.name, "prefixes": d.prefixes},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _dir_view(d)


@router.delete("/directions/{did}")
def delete_direction(did: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    ns.write_lock(ctx.db)
    d = ctx.db.get(DialDirection, did)
    if d is None:
        raise HTTPException(404, "Направление не найдено")
    if d.kind == "internal":
        raise HTTPException(409, "Внутреннее направление удалить нельзя")
    write_audit(
        ctx.db,
        "direction_deleted",
        user_id=ctx.user.id,
        object_type="direction",
        object_id=d.id,
        details={"name": d.name},
        ip=ctx.ip,
    )
    ctx.db.delete(d)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- профили прав --------------------------------------------------------------------------


class ProfileIn(BaseModel):
    name: str
    description: str | None = None
    max_call_seconds: int | None = None

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 64:
            raise ValueError("Название: от 1 до 64 знаков")
        return v

    @field_validator("max_call_seconds")
    @classmethod
    def _m(cls, v: int | None) -> int | None:
        if v is not None and v <= 0:
            raise ValueError("Лимит длительности должен быть больше нуля")
        return v


class MatrixIn(BaseModel):
    cells: dict[int, bool]


def _profile_view(ctx: Ctx, p: DialProfile) -> dict[str, Any]:
    cells = {
        r.direction_id: r.allow
        for r in ctx.db.scalars(
            select(DialRule).where(DialRule.profile_id == p.id, DialRule.direction_id.is_not(None))
        )
    }
    users = ctx.db.scalars(
        select(Extension).where(Extension.profile_id == p.id, Extension.is_deleted.is_(False))
    ).all()
    groups = ctx.db.scalars(select(Group).where(Group.profile_id == p.id)).all()
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "max_call_seconds": p.max_call_seconds,
        "cells": cells,
        "extensions": len(users),
        "groups": len(groups),
        "assigned_extensions": [{"id": e.id, "number": e.number, "name": e.name} for e in users],
        "assigned_groups": [{"id": g.id, "name": g.name} for g in groups],
    }


def _profile_or_404(ctx: Ctx, pid: int) -> DialProfile:
    p = ctx.db.get(DialProfile, pid)
    if p is None:
        raise HTTPException(404, "Профиль не найден")
    return p


@router.get("/profiles")
def list_profiles(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        _profile_view(ctx, p)
        for p in ctx.db.scalars(select(DialProfile).order_by(DialProfile.name))
    ]


@router.post("/profiles", status_code=201)
def create_profile(body: ProfileIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    p = DialProfile(
        name=body.name,
        description=body.description,
        max_call_seconds=body.max_call_seconds,
        updated_by=ctx.user.id,
    )
    ctx.db.add(p)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Профиль с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "profile_created",
        user_id=ctx.user.id,
        object_type="profile",
        object_id=p.id,
        details={"name": p.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _profile_view(ctx, p)


@router.put("/profiles/{pid}")
def update_profile(pid: int, body: ProfileIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    p = _profile_or_404(ctx, pid)
    p.name, p.description, p.max_call_seconds = body.name, body.description, body.max_call_seconds
    p.updated_by = ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Профиль с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "profile_changed",
        user_id=ctx.user.id,
        object_type="profile",
        object_id=p.id,
        details={"name": p.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _profile_view(ctx, p)


@router.put("/profiles/{pid}/matrix")
def set_matrix(pid: int, body: MatrixIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    p = _profile_or_404(ctx, pid)
    known = {d.id for d in ctx.db.scalars(select(DialDirection))}
    if set(body.cells) - known:
        raise HTTPException(422, "Неизвестное направление")
    existing = {
        r.direction_id: r
        for r in ctx.db.scalars(
            select(DialRule).where(DialRule.profile_id == p.id, DialRule.direction_id.is_not(None))
        )
    }
    for did, allow in body.cells.items():
        if did in existing:
            existing[did].allow = allow
            existing[did].updated_by = ctx.user.id
        else:
            ctx.db.add(
                DialRule(profile_id=p.id, direction_id=did, allow=allow, updated_by=ctx.user.id)
            )
    write_audit(
        ctx.db,
        "profile_matrix_changed",
        user_id=ctx.user.id,
        object_type="profile",
        object_id=p.id,
        details={"cells": {str(k): v for k, v in body.cells.items()}},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _profile_view(ctx, p)


@router.delete("/profiles/{pid}")
def delete_profile(pid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    ns.write_lock(ctx.db)
    p = _profile_or_404(ctx, pid)
    v = _profile_view(ctx, p)
    if v["extensions"] or v["groups"]:
        raise HTTPException(409, "Профиль назначен номерам или группам: сначала снимите назначение")
    write_audit(
        ctx.db,
        "profile_deleted",
        user_id=ctx.user.id,
        object_type="profile",
        object_id=p.id,
        details={"name": p.name},
        ip=ctx.ip,
    )
    ctx.db.delete(p)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- исключения «всегда разрешено / запрещено» -----------------------------------------------


class ExceptionIn(BaseModel):
    profile_id: int | None = None  # пусто — для всех
    pattern: str
    allow: bool = True
    match_type: str = "prefix"

    @field_validator("match_type")
    @classmethod
    def _match(cls, value: str) -> str:
        if value not in ("prefix", "exact"):
            raise ValueError("Выберите точный номер или начало номера")
        return value

    @field_validator("pattern")
    @classmethod
    def _p(cls, v: str) -> str:
        return _digits(v, "Номер или префикс")


def _exc_view(r: DialRule) -> dict[str, Any]:
    return {
        "id": r.id,
        "profile_id": r.profile_id,
        "pattern": r.pattern,
        "allow": r.allow,
        "match_type": r.match_type,
    }


@router.get("/exceptions")
def list_exceptions(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(
        select(DialRule).where(DialRule.direction_id.is_(None)).order_by(DialRule.pattern)
    )
    return [_exc_view(r) for r in rows]


@router.post("/exceptions", status_code=201)
def create_exception(body: ExceptionIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    if body.profile_id is not None:
        _profile_or_404(ctx, body.profile_id)
    r = DialRule(
        profile_id=body.profile_id,
        pattern=body.pattern,
        allow=body.allow,
        match_type=body.match_type,
        updated_by=ctx.user.id,
    )
    ctx.db.add(r)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Такое исключение уже есть") from e
    write_audit(
        ctx.db,
        "exception_created",
        user_id=ctx.user.id,
        object_type="exception",
        object_id=r.id,
        details={"pattern": r.pattern, "allow": r.allow, "profile_id": r.profile_id},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _exc_view(r)


@router.delete("/exceptions/{rid}")
def delete_exception(rid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    ns.write_lock(ctx.db)
    r = ctx.db.get(DialRule, rid)
    if r is None or r.direction_id is not None:
        raise HTTPException(404, "Исключение не найдено")
    write_audit(
        ctx.db,
        "exception_deleted",
        user_id=ctx.user.id,
        object_type="exception",
        object_id=r.id,
        details={"pattern": r.pattern},
        ip=ctx.ip,
    )
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "deleted"}


def _check_prefixes(ctx: Ctx, prefixes: list[str], skip: int | None = None) -> None:
    for row in ctx.db.scalars(select(DialDirection).where(DialDirection.id != (skip or 0))):
        overlap = set(prefixes) & set(row.prefixes or [])
        if overlap:
            raise HTTPException(
                409, f"Префикс {sorted(overlap)[0]} уже задан у направления «{row.name}»"
            )


@router.put("/exceptions/{rid}")
def update_exception(rid: int, body: ExceptionIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    row = ctx.db.get(DialRule, rid)
    if row is None or row.direction_id is not None:
        raise HTTPException(404, "Исключение не найдено")
    if body.profile_id is not None:
        _profile_or_404(ctx, body.profile_id)
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    row.updated_by = ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as exc:
        ctx.db.rollback()
        raise HTTPException(409, "Такое исключение уже есть") from exc
    write_audit(
        ctx.db,
        "exception_changed",
        user_id=ctx.user.id,
        object_type="exception",
        object_id=rid,
        details=body.model_dump(),
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _exc_view(row)


# ---- проверка набора -----------------------------------------------------------------------


@router.get("/dial/check")
def dial_check(
    caller: str = Query(...), dialled: str = Query(...), ctx: Ctx = Depends(edit)
) -> dict[str, Any]:
    if not DIGITS.match(caller) or not DIGITS.match(dialled):
        raise HTTPException(422, "Номера: только цифры")
    return ns.check_call(ctx.db, caller, dialled)
