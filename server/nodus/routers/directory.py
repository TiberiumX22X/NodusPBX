"""Справочник сотрудников: то, что видят телефоны в корпоративной книге."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock, csvsafe
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import DirectoryEntry, Extension

router = APIRouter(prefix="/api", tags=["directory"])
edit = require_permission("extensions.edit")

MOBILE = re.compile(r"^[0-9+()\- ]{3,32}$")


class EntryIn(BaseModel):
    full_name: str
    position: str | None = None
    department: str | None = None
    number: str | None = None  # внутренний номер
    mobile: str | None = None
    email: str | None = None
    status: str = "active"  # active — работает, dismissed — уволен
    substitute_id: int | None = None
    show_on_phones: bool = True

    @field_validator("full_name")
    @classmethod
    def _n(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("ФИО: от 1 до 128 знаков")
        return v

    @field_validator("position", "department", "number", "mobile", "email")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v is not None and not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,189}", v):
            raise ValueError("Почта: адрес вида имя@домен")
        return v

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        if v not in ("active", "dismissed"):
            raise ValueError("Статус: active или dismissed")
        return v

    @field_validator("mobile")
    @classmethod
    def _mobile(cls, v: str | None) -> str | None:
        if v is not None and not MOBILE.match(v):
            raise ValueError("Мобильный: цифры, +, скобки, дефис, пробел")
        return v


def _views(db: Session, entries: list[DirectoryEntry]) -> list[dict[str, Any]]:
    numbers = {e.id: e.number for e in db.scalars(select(Extension))}
    names = {e.id: e.full_name for e in db.scalars(select(DirectoryEntry))}
    return [
        {
            "id": e.id,
            "full_name": e.full_name,
            "position": e.position,
            "department": e.department,
            "number": numbers.get(e.extension_id) if e.extension_id else None,
            "mobile": e.mobile,
            "email": e.email,
            "status": e.status,
            "dismissed_at": e.dismissed_at.isoformat() if e.dismissed_at else None,
            "external": e.ldap_dn is not None,
            "substitute_id": e.substitute_id,
            "substitute": names.get(e.substitute_id) if e.substitute_id else None,
            "show_on_phones": e.show_on_phones,
        }
        for e in entries
    ]


def _extension_id(db: Session, number: str | None) -> int | None:
    if number is None:
        return None
    ext = db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )
    if ext is None:
        raise HTTPException(422, f"Добавочного {number} нет в системе")
    return ext.id


def _apply(ctx: Ctx, e: DirectoryEntry, body: EntryIn) -> None:
    if body.substitute_id is not None:
        sub = ctx.db.get(DirectoryEntry, body.substitute_id)
        if sub is None or sub.is_deleted:
            raise HTTPException(422, "Нет такого замещающего")
        if sub.id == e.id:
            raise HTTPException(422, "Сотрудник не может замещать сам себя")
    e.full_name, e.position, e.department = body.full_name, body.position, body.department
    e.extension_id = _extension_id(ctx.db, body.number)
    e.mobile, e.substitute_id, e.show_on_phones = (
        body.mobile,
        body.substitute_id,
        body.show_on_phones and body.status == "active",
    )
    e.email = body.email
    if body.status != e.status:
        e.dismissed_at = clock.utcnow() if body.status == "dismissed" else None
    e.status = body.status
    e.updated_by = ctx.user.id


def _get(ctx: Ctx, eid: int) -> DirectoryEntry:
    e = ctx.db.get(DirectoryEntry, eid)
    if e is None or e.is_deleted:
        raise HTTPException(404, "Запись не найдена")
    return e


@router.get("/directory")
def list_entries(
    q: str | None = Query(None), department: str | None = Query(None), ctx: Ctx = Depends(edit)
) -> list[dict[str, Any]]:
    stmt = select(DirectoryEntry).where(DirectoryEntry.is_deleted.is_(False))
    if department:
        stmt = stmt.where(DirectoryEntry.department == department)
    rows = _views(ctx.db, list(ctx.db.scalars(stmt)))
    if q:
        n = q.strip().casefold()
        rows = [
            r
            for r in rows
            if n in r["full_name"].casefold()
            or n in (r["number"] or "")
            or n in (r["position"] or "").casefold()
        ]
    return sorted(rows, key=lambda r: r["full_name"].casefold())


@router.post("/directory", status_code=201)
def create_entry(body: EntryIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    e = DirectoryEntry(full_name=body.full_name)
    _apply(ctx, e, body)
    ctx.db.add(e)
    ctx.db.flush()
    write_audit(
        ctx.db,
        "directory_created",
        user_id=ctx.user.id,
        object_type="directory",
        object_id=e.id,
        details={"name": e.full_name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _views(ctx.db, [e])[0]


@router.put("/directory/{eid}")
def update_entry(eid: int, body: EntryIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    e = _get(ctx, eid)
    _apply(ctx, e, body)
    write_audit(
        ctx.db,
        "directory_changed",
        user_id=ctx.user.id,
        object_type="directory",
        object_id=e.id,
        details={"name": e.full_name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _views(ctx.db, [e])[0]


@router.delete("/directory/{eid}")
def delete_entry(eid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    e = _get(ctx, eid)
    e.is_deleted = True
    e.deleted_at = clock.utcnow()
    e.updated_by = ctx.user.id
    write_audit(
        ctx.db,
        "directory_deleted",
        user_id=ctx.user.id,
        object_type="directory",
        object_id=e.id,
        details={"name": e.full_name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"status": "deleted"}


@router.get("/directory-export.csv")
def export_csv(ctx: Ctx = Depends(edit)) -> Response:
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    w.writerow(["full_name", "position", "department", "number", "mobile", "substitute", "show"])
    for r in list_entries(None, None, ctx):
        w.writerow(
            [
                r["full_name"],
                r["position"] or "",
                r["department"] or "",
                r["number"] or "",
                r["mobile"] or "",
                r["substitute"] or "",
                1 if r["show_on_phones"] else 0,
            ]
        )
    write_audit(ctx.db, "directory_exported", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return Response(
        "﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="directory.csv"'},
    )


class ImportIn(BaseModel):
    csv: str


@router.post("/directory-import")
def import_csv(body: ImportIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Столбцы: full_name;position;department;number;mobile;substitute;show.

    Замещающий указывается ФИО из этого же файла или уже имеющегося справочника.
    """
    db = ctx.db
    created: list[DirectoryEntry] = []
    errors: list[dict[str, Any]] = []
    pending_sub: list[tuple[DirectoryEntry, str]] = []
    rows = list(csv.reader(io.StringIO(body.csv.lstrip("﻿")), delimiter=";"))
    for line_no, row in enumerate(rows, start=1):
        if not row or not "".join(row).strip():
            continue
        if line_no == 1 and row[0].strip().lower() == "full_name":
            continue
        row = [c.strip() for c in row] + [""] * 7
        sp = db.begin_nested()
        try:
            item = EntryIn(
                full_name=row[0],
                position=row[1],
                department=row[2],
                number=row[3],
                mobile=row[4],
                show_on_phones=row[6] not in ("0", "нет"),
            )
            e = DirectoryEntry(full_name=item.full_name)
            _apply(ctx, e, item)
            db.add(e)
            db.flush()
            sp.commit()
            created.append(e)
            if row[5]:
                pending_sub.append((e, row[5]))
        except HTTPException as exc:
            sp.rollback()
            errors.append({"line": line_no, "error": str(exc.detail)})
        except ValueError as exc:
            sp.rollback()
            errors.append({"line": line_no, "error": str(exc)})
    by_name = {
        e.full_name: e.id
        for e in db.scalars(select(DirectoryEntry).where(DirectoryEntry.is_deleted.is_(False)))
    }
    for e, name in pending_sub:
        sub_id = by_name.get(name)
        if sub_id is None or sub_id == e.id:
            errors.append({"line": 0, "error": f"{e.full_name}: замещающий «{name}» не найден"})
        else:
            e.substitute_id = sub_id
    write_audit(
        db,
        "directory_imported",
        user_id=ctx.user.id,
        details={"created": len(created), "errors": len(errors)},
        ip=ctx.ip,
    )
    db.commit()
    return {"created": [e.full_name for e in created], "errors": errors}
