"""Добавочные номера, группы и пароли SIP."""

from __future__ import annotations

import csv
import io
import re
import secrets
import string
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nodus import clock, csvsafe
from nodus import numbering_service as ns
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any, require_permission
from nodus.models import (
    DialProfile,
    Extension,
    ExtensionGroup,
    ExtensionSecret,
    Group,
)
from nodus.security import decrypt, encrypt
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api", tags=["extensions"])
edit = require_permission("extensions.edit")
view_list = require_any("extensions.edit", "conferences.operate")

NUMBER = re.compile(r"^[0-9]{1,32}$")
MODES = ("off", "optional", "required")
STATUSES = ("active", "disabled")
_ALPHABET = string.ascii_letters + string.digits


def new_sip_password() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(20))


class ExtensionIn(BaseModel):
    number: str
    name: str
    profile_id: int | None = None
    group_ids: list[int] = []
    max_registrations: int | None = None
    srtp_mode: str = "off"
    tls_mode: str = "off"
    webrtc: bool = False
    status: str = "active"

    @field_validator("number")
    @classmethod
    def _num(cls, v: str) -> str:
        v = v.strip()
        if not NUMBER.match(v):
            raise ValueError("Номер: только цифры, до 32 знаков")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Имя: от 1 до 128 знаков")
        return v

    @field_validator("srtp_mode", "tls_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v not in MODES:
            raise ValueError("Режим: off, optional или required")
        return v

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        if v not in STATUSES:
            raise ValueError("Состояние: active или disabled")
        return v

    @field_validator("max_registrations")
    @classmethod
    def _maxreg(cls, v: int | None) -> int | None:
        if v is not None and v < 1:
            raise ValueError("Регистраций должно быть не меньше одной")
        return v


def _group_map(db: Session) -> dict[int, list[int]]:
    out: dict[int, list[int]] = {}
    for eid, gid in db.execute(select(ExtensionGroup.extension_id, ExtensionGroup.group_id)):
        out.setdefault(eid, []).append(gid)
    return out


def _view(
    db: Session,
    e: Extension,
    groups: dict[int, list[int]],
    profiles: dict[int, str],
    gprofile: dict[int, int | None],
) -> dict[str, Any]:
    gids = sorted(groups.get(e.id, []))
    inherited = sorted({gprofile[g] for g in gids if gprofile.get(g)})
    return {
        "id": e.id,
        "number": e.number,
        "name": e.name,
        "profile_id": e.profile_id,
        "profile": profiles.get(e.profile_id) if e.profile_id else None,
        "inherited_profiles": [profiles[p] for p in inherited if p in profiles],
        "group_ids": gids,
        "max_registrations": e.max_registrations,
        "srtp_mode": e.srtp_mode,
        "webrtc": e.webrtc,
        "tls_mode": e.tls_mode,
        "status": e.status,
    }


def _ctx_maps(db: Session) -> tuple[dict[int, list[int]], dict[int, str], dict[int, int | None]]:
    profiles = {p.id: p.name for p in db.scalars(select(DialProfile))}
    gprofile = {g.id: g.profile_id for g in db.scalars(select(Group))}
    return _group_map(db), profiles, gprofile


def _one(ctx: Ctx, e: Extension) -> dict[str, Any]:
    g, p, gp = _ctx_maps(ctx.db)
    return _view(ctx.db, e, g, p, gp)


def _get(ctx: Ctx, eid: int) -> Extension:
    e = ctx.db.get(Extension, eid)
    if e is None or e.is_deleted:
        raise HTTPException(404, "Добавочный не найден")
    return e


def _validate_refs(ctx: Ctx, body: ExtensionIn) -> None:
    if body.profile_id is not None and ctx.db.get(DialProfile, body.profile_id) is None:
        raise HTTPException(422, "Нет такого профиля прав")
    if body.group_ids:
        found = set(ctx.db.scalars(select(Group.id).where(Group.id.in_(body.group_ids))))
        if found != set(body.group_ids):
            raise HTTPException(422, "Нет такой группы")


def _set_groups(ctx: Ctx, e: Extension, group_ids: list[int]) -> None:
    ctx.db.execute(delete(ExtensionGroup).where(ExtensionGroup.extension_id == e.id))
    for gid in sorted(set(group_ids)):
        ctx.db.add(ExtensionGroup(extension_id=e.id, group_id=gid))


def _store_secret(ctx: Ctx, e: Extension, password: str) -> None:
    row = ctx.db.scalar(select(ExtensionSecret).where(ExtensionSecret.extension_id == e.id))
    if row is None:
        ctx.db.add(ExtensionSecret(extension_id=e.id, secret_value=encrypt(password)))
    else:
        row.secret_value = encrypt(password)
        row.changed_at = clock.utcnow()


def create_row(ctx: Ctx, body: ExtensionIn) -> tuple[Extension, str]:
    db = ctx.db
    if not ns.in_any_range(db, body.number):
        raise HTTPException(422, "Номер не входит ни в один диапазон номерного плана")
    from nodus import callflow_service as cf

    owner = cf.number_owner(db, body.number)
    if owner and not owner.startswith("добавочный"):
        raise HTTPException(409, f"Номер уже занят: {owner}")
    _validate_refs(ctx, body)
    maxreg = body.max_registrations or int(get_setting(db, "extensions.default_max_registrations"))
    e = Extension(
        number=body.number,
        name=body.name,
        profile_id=body.profile_id,
        max_registrations=maxreg,
        srtp_mode=body.srtp_mode,
        tls_mode=body.tls_mode,
        webrtc=body.webrtc,
        status=body.status,
        updated_by=ctx.user.id,
    )
    db.add(e)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Такой добавочный уже есть") from exc
    _set_groups(ctx, e, body.group_ids)
    password = new_sip_password()
    _store_secret(ctx, e, password)
    write_audit(
        db,
        "extension_created",
        user_id=ctx.user.id,
        object_type="extension",
        object_id=e.id,
        details={"number": e.number},
        ip=ctx.ip,
    )
    return e, password


@router.get("/extensions")
def list_extensions(
    q: str | None = Query(None),
    profile_id: int | None = Query(None),
    status: str | None = Query(None),
    ctx: Ctx = Depends(view_list),
) -> list[dict[str, Any]]:
    stmt = select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
    if profile_id is not None:
        stmt = stmt.where(Extension.profile_id == profile_id)
    if status:
        stmt = stmt.where(Extension.status == status)
    if q:
        like = f"%{q.strip().replace('%', '').replace('_', '')}%"
        stmt = stmt.where(Extension.number.ilike(like) | Extension.name.ilike(like))
    g, p, gp = _ctx_maps(ctx.db)
    return [_view(ctx.db, e, g, p, gp) for e in ctx.db.scalars(stmt)]


@router.post("/extensions", status_code=201)
def create_extension(body: ExtensionIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    e, password = create_row(ctx, body)
    ctx.db.commit()
    return {**_one(ctx, e), "sip_password": password}


@router.put("/extensions/{eid}")
def update_extension(eid: int, body: ExtensionIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    e = _get(ctx, eid)
    if body.number != e.number:
        raise HTTPException(422, "Номер добавочного менять нельзя: создайте новый и удалите старый")
    _validate_refs(ctx, body)
    e.name, e.profile_id, e.srtp_mode = body.name, body.profile_id, body.srtp_mode
    e.tls_mode, e.status, e.updated_by = body.tls_mode, body.status, ctx.user.id
    e.webrtc = body.webrtc
    if body.max_registrations:
        e.max_registrations = body.max_registrations
    _set_groups(ctx, e, body.group_ids)
    write_audit(
        ctx.db,
        "extension_changed",
        user_id=ctx.user.id,
        object_type="extension",
        object_id=e.id,
        details={"number": e.number},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _one(ctx, e)


@router.delete("/extensions/{eid}")
def delete_extension(eid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    e = _get(ctx, eid)
    e.is_deleted = True
    e.deleted_at = clock.utcnow()
    e.updated_by = ctx.user.id
    ctx.db.execute(delete(ExtensionSecret).where(ExtensionSecret.extension_id == e.id))
    ctx.db.execute(delete(ExtensionGroup).where(ExtensionGroup.extension_id == e.id))
    write_audit(
        ctx.db,
        "extension_deleted",
        user_id=ctx.user.id,
        object_type="extension",
        object_id=e.id,
        details={"number": e.number},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"status": "deleted"}


@router.get("/extensions/{eid}/secret")
def show_secret(eid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    e = _get(ctx, eid)
    row = ctx.db.scalar(select(ExtensionSecret).where(ExtensionSecret.extension_id == e.id))
    if row is None:
        raise HTTPException(404, "Пароль не задан")
    write_audit(
        ctx.db,
        "extension_secret_viewed",
        user_id=ctx.user.id,
        object_type="extension",
        object_id=e.id,
        details={"number": e.number},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"sip_password": decrypt(row.secret_value)}


@router.post("/extensions/{eid}/secret")
def regenerate_secret(eid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    e = _get(ctx, eid)
    password = new_sip_password()
    _store_secret(ctx, e, password)
    write_audit(
        ctx.db,
        "extension_secret_changed",
        user_id=ctx.user.id,
        object_type="extension",
        object_id=e.id,
        details={"number": e.number},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"sip_password": password}


# ---- CSV -----------------------------------------------------------------------------------


@router.get("/extensions-export.csv")
def export_csv(ctx: Ctx = Depends(edit)) -> Response:
    g, p, _ = _ctx_maps(ctx.db)
    names = {x.id: x.name for x in ctx.db.scalars(select(Group))}
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    w.writerow(["number", "name", "profile", "groups", "status"])
    for e in ctx.db.scalars(
        select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
    ):
        w.writerow(
            [
                e.number,
                e.name,
                p.get(e.profile_id, "") if e.profile_id else "",
                "|".join(names[i] for i in sorted(g.get(e.id, []))),
                e.status,
            ]
        )
    write_audit(ctx.db, "extensions_exported", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return Response(
        "﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="extensions.csv"'},
    )


class ImportIn(BaseModel):
    csv: str


@router.post("/extensions-import")
def import_csv(body: ImportIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Столбцы: number;name[;profile][;groups]. Строки с ошибками пропускаются."""
    db = ctx.db
    profiles = {p.name: p.id for p in db.scalars(select(DialProfile))}
    groups = {x.name: x.id for x in db.scalars(select(Group))}
    created: list[str] = []
    errors: list[dict[str, Any]] = []
    rows = list(csv.reader(io.StringIO(body.csv.lstrip("﻿")), delimiter=";"))
    for line_no, row in enumerate(rows, start=1):
        if not row or not "".join(row).strip():
            continue
        if line_no == 1 and row[0].strip().lower() == "number":
            continue
        row = [c.strip() for c in row] + [""] * 4
        try:
            pid = profiles[row[2]] if row[2] else None
            gids = [groups[n] for n in row[3].split("|") if n]
        except KeyError as exc:
            errors.append({"line": line_no, "error": f"Нет профиля или группы: {exc.args[0]}"})
            continue
        sp = db.begin_nested()
        try:
            item = ExtensionIn(number=row[0], name=row[1], profile_id=pid, group_ids=gids)
            create_row(ctx, item)
            sp.commit()
            created.append(row[0])
        except HTTPException as exc:
            sp.rollback()
            errors.append({"line": line_no, "error": str(exc.detail)})
        except ValueError as exc:
            sp.rollback()
            errors.append({"line": line_no, "error": str(exc)})
    write_audit(
        db,
        "extensions_imported",
        user_id=ctx.user.id,
        details={"created": len(created), "errors": len(errors)},
        ip=ctx.ip,
    )
    db.commit()
    return {"created": created, "errors": errors}


# ---- группы --------------------------------------------------------------------------------


class GroupIn(BaseModel):
    name: str
    parent_id: int | None = None
    profile_id: int | None = None
    paging_priority: int = 0

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v


def _gview(ctx: Ctx, g: Group) -> dict[str, Any]:
    members = ctx.db.scalars(
        select(ExtensionGroup.extension_id).where(ExtensionGroup.group_id == g.id)
    ).all()
    return {
        "id": g.id,
        "name": g.name,
        "parent_id": g.parent_id,
        "kind": g.kind,
        "profile_id": g.profile_id,
        "paging_priority": g.paging_priority,
        "members": len(members),
    }


def _gcheck(ctx: Ctx, body: GroupIn, gid: int | None) -> None:
    if body.profile_id is not None and ctx.db.get(DialProfile, body.profile_id) is None:
        raise HTTPException(422, "Нет такого профиля прав")
    if body.parent_id is not None:
        if body.parent_id == gid:
            raise HTTPException(422, "Группа не может быть вложена в себя")
        parent = ctx.db.get(Group, body.parent_id)
        if parent is None:
            raise HTTPException(422, "Нет такой родительской группы")
        seen = {gid}
        while parent is not None and parent.parent_id is not None:
            if parent.parent_id in seen:
                raise HTTPException(422, "Вложенность замыкается в круг")
            parent = ctx.db.get(Group, parent.parent_id)


@router.get("/groups")
def list_groups(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        _gview(ctx, g)
        for g in ctx.db.scalars(select(Group).where(Group.kind == "division").order_by(Group.name))
    ]


@router.post("/groups", status_code=201)
def create_group(body: GroupIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _gcheck(ctx, body, None)
    g = Group(
        name=body.name,
        parent_id=body.parent_id,
        profile_id=body.profile_id,
        paging_priority=body.paging_priority,
        kind="division",
        updated_by=ctx.user.id,
    )
    ctx.db.add(g)
    ctx.db.flush()
    write_audit(
        ctx.db,
        "group_created",
        user_id=ctx.user.id,
        object_type="group",
        object_id=g.id,
        details={"name": g.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _gview(ctx, g)


def _group_or_404(ctx: Ctx, gid: int) -> Group:
    g = ctx.db.get(Group, gid)
    if g is None or g.kind != "division":
        raise HTTPException(404, "Группа не найдена")
    return g


@router.put("/groups/{gid}")
def update_group(gid: int, body: GroupIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    g = _group_or_404(ctx, gid)
    _gcheck(ctx, body, gid)
    g.name, g.parent_id, g.profile_id = body.name, body.parent_id, body.profile_id
    g.paging_priority, g.updated_by = body.paging_priority, ctx.user.id
    write_audit(
        ctx.db,
        "group_changed",
        user_id=ctx.user.id,
        object_type="group",
        object_id=g.id,
        details={"name": g.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _gview(ctx, g)


@router.delete("/groups/{gid}")
def delete_group(gid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    g = _group_or_404(ctx, gid)
    if ctx.db.scalar(select(Group.id).where(Group.parent_id == g.id).limit(1)):
        raise HTTPException(409, "В группе есть вложенные группы")
    write_audit(
        ctx.db,
        "group_deleted",
        user_id=ctx.user.id,
        object_type="group",
        object_id=g.id,
        details={"name": g.name},
        ip=ctx.ip,
    )
    ctx.db.delete(g)
    ctx.db.commit()
    return {"status": "deleted"}
