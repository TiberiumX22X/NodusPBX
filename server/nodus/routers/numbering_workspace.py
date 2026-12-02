"""Редактирование порядка и матрицы одним атомарным сохранением, без звонков."""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from nodus import callflow_service, routing_service
from nodus import numbering_service as ns
from nodus.audit import write_audit
from nodus.deps import Ctx
from nodus.models import DialDirection
from nodus.routers.numbering import (
    DirectionIn,
    MatrixIn,
    edit,
    list_directions,
    list_exceptions,
    list_profiles,
)

router = APIRouter(prefix="/api/numbering", tags=["numbering"])


def _version(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _issues(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    pairs = [(d["name"], p) for d in rows if d["kind"] == "prefix" for p in d["prefixes"]]
    result = []
    for i, (name, prefix) in enumerate(pairs):
        for other, pre in pairs[i + 1 :]:
            if prefix == pre:
                result.append({"kind": "duplicate", "detail": f"{prefix}: «{name}» и «{other}»"})
            elif prefix.startswith(pre) or pre.startswith(prefix):
                longer = max((prefix, pre), key=len)
                result.append(
                    {
                        "kind": "overlap",
                        "detail": f"{prefix} / {pre}: побеждает {longer}, независимо от порядка",
                    }
                )
    return result


@router.get("/workspace")
def workspace(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    directions = list_directions(ctx)
    profiles = list_profiles(ctx)
    return {
        "directions": directions,
        "profiles": profiles,
        "exceptions": list_exceptions(ctx),
        "direction_version": _version(directions),
        "matrix_version": _version([directions, profiles]),
        "issues": _issues(directions),
    }


class OrderedDirection(DirectionIn):
    id: int


class LayoutIn(BaseModel):
    version: str
    directions: list[OrderedDirection] = Field(max_length=1000)


@router.put("/directions")
def save_directions(body: LayoutIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    rows = list(ctx.db.scalars(select(DialDirection).with_for_update()))
    old = list_directions(ctx)
    if body.version != _version(old):
        raise HTTPException(
            409, "Направления изменились в другом окне. Обновите данные и повторите"
        )
    ids = [d.id for d in body.directions]
    if len(ids) != len(set(ids)) or set(ids) != {r.id for r in rows}:
        raise HTTPException(409, "Состав направлений изменился. Обновите данные")
    names = [d.name for d in body.directions]
    if len(set(names)) != len(names):
        raise HTTPException(409, "Названия направлений должны отличаться")
    by_id = {r.id: r for r in rows}
    final = []
    for d in body.directions:
        if by_id[d.id].kind == "internal" and d.prefixes:
            raise HTTPException(422, "Внутренние номера определяются диапазонами")
        final.append({"name": d.name, "kind": by_id[d.id].kind, "prefixes": d.prefixes})
    errors = [i["detail"] for i in _issues(final) if i["kind"] == "duplicate"]
    if errors:
        raise HTTPException(
            409, "Один префикс не может принадлежать разным направлениям: " + errors[0]
        )
    # Разрешаем взаимный обмен названиями без промежуточной ошибки UNIQUE.
    token = uuid4().hex[:16]
    for row in rows:
        row.name = f"__layout_{token}_{row.id}"
    ctx.db.flush()
    for i, d in enumerate(body.directions):
        row = by_id[d.id]
        row.name, row.prefixes, row.sort_order, row.updated_by = (
            d.name,
            d.prefixes,
            i + 1,
            ctx.user.id,
        )
    write_audit(
        ctx.db,
        "directions_layout_saved",
        user_id=ctx.user.id,
        object_type="direction",
        details={"order": ids},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return workspace(ctx)


class ProfileCells(MatrixIn):
    id: int


class MatricesIn(BaseModel):
    version: str
    profiles: list[ProfileCells] = Field(max_length=1000)


@router.put("/matrix")
def save_matrices(body: MatricesIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ns.write_lock(ctx.db)
    state = workspace(ctx)
    if body.version != state["matrix_version"]:
        raise HTTPException(409, "Профили или направления изменились. Обновите данные и повторите")
    ids = [p.id for p in body.profiles]
    if len(ids) != len(set(ids)) or set(ids) != {p["id"] for p in state["profiles"]}:
        raise HTTPException(409, "Состав профилей изменился")
    dids = {d["id"] for d in state["directions"]}
    if any(set(p.cells) != dids for p in body.profiles):
        raise HTTPException(422, "Матрица должна содержать все направления")
    # Записи без промежуточного commit: общий откат при любой ошибке.
    from nodus.models import DialRule

    existing = {
        (r.profile_id, r.direction_id): r
        for r in ctx.db.scalars(select(DialRule).where(DialRule.direction_id.is_not(None)))
    }
    for p in body.profiles:
        for did, allow in p.cells.items():
            row = existing.get((p.id, did))
            if row is None:
                row = DialRule(profile_id=p.id, direction_id=did, allow=allow)
                ctx.db.add(row)
            row.allow, row.updated_by = allow, ctx.user.id
    write_audit(
        ctx.db,
        "profiles_matrix_saved",
        user_id=ctx.user.id,
        object_type="profile",
        details={"profiles": ids},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return workspace(ctx)


@router.get("/check")
def check(
    caller: str = Query(pattern=r"^[0-9]{1,32}$"),
    dialled: str = Query(pattern=r"^[0-9]{1,32}$"),
    ctx: Ctx = Depends(edit),
) -> dict[str, Any]:
    access = ns.check_call(ctx.db, caller, dialled, explain=True)
    routing = routing_service.resolve_outbound(ctx.db, caller, dialled)
    internal = ns.in_any_range(ctx.db, dialled)
    owner = callflow_service.number_owner(ctx.db, dialled) if internal else None
    return {
        "access": access,
        "routing": routing,
        "internal": internal,
        "target": owner,
        "max_duration_seconds": ns.effective_max_duration(ctx.db, caller),
    }
