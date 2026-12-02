"""Переадресация добавочных: таблица «у кого что стоит», правка пачкой, аудит."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from nodus import forward_service as fwd
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import CallForward, Extension, RingGroup
from nodus.models.forwarding import CONDITIONS, DEST_TYPES

router = APIRouter(prefix="/api", tags=["forwarding"])
edit = require_permission("forwarding.edit")
NUMBER = re.compile(r"^\+?[0-9*#]{2,31}$")
STATUS_LABEL = {"active": "Действует", "scheduled": "По расписанию", "ended": "Закончилась",
                "off": "Выключена"}  # fmt: skip


class ForwardBody(BaseModel):
    condition: str = "always"
    dest_type: str
    dest_id: int | None = None
    dest_number: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timeout_seconds: int | None = Field(default=None, ge=5, le=600)
    temporary_mode: bool = False
    cancel_temporary: bool = False
    enabled: bool = True
    note: str | None = None

    @field_validator("condition")
    @classmethod
    def _cond(cls, v: str) -> str:
        if v not in CONDITIONS:
            raise ValueError("Условие: всегда, занято, не отвечает или недоступен")
        return v

    @field_validator("dest_type")
    @classmethod
    def _dest(cls, v: str) -> str:
        if v not in DEST_TYPES:
            raise ValueError("Куда: добавочный, группа вызова или внешний номер")
        return v

    @field_validator("dest_number")
    @classmethod
    def _num(cls, v: str | None) -> str | None:
        v = (v or "").strip().replace(" ", "").replace("-", "")
        return v or None


class ForwardCreate(ForwardBody):
    extension_ids: list[int]


def _view(db, r: CallForward, exts: dict[int, Extension], day: date) -> dict[str, Any]:  # noqa: ANN001
    e = exts.get(r.extension_id)
    from nodus import clock
    from nodus.stationtime import station_tz
    st = fwd.status(fwd.effective(db, r), day,
                    clock.utcnow().astimezone(station_tz(db)).replace(tzinfo=None))
    return {
        "id": r.id, "extension_id": r.extension_id,
        "number": e.number if e else None, "name": e.name if e else None,
        "condition": r.condition, "condition_label": fwd.CONDITION_LABEL[r.condition],
        "dest_type": r.dest_type, "dest_id": r.dest_id, "dest_number": r.dest_number,
        "target": fwd.target_text(db, r),
        "starts_on": r.starts_on.isoformat() if r.starts_on else None,
        "ends_on": r.ends_on.isoformat() if r.ends_on else None,
        "enabled": r.enabled, "status": st, "status_label": STATUS_LABEL[st],
        "starts_at": r.starts_at.isoformat() if r.starts_at else None,
        "ends_at": r.ends_at.isoformat() if r.ends_at else None,
        "timeout_seconds": r.timeout_seconds, "temporary": r.temporary,
        "temporary_active": fwd.effective(db, r) is not r,
        "effective_target": fwd.target_text(db, fwd.effective(db, r)),
        "external": r.dest_type == "external", "note": r.note,
    }  # fmt: skip


def _check(ctx: Ctx, ext_ids: list[int], body: ForwardBody) -> None:
    db = ctx.db
    if body.cancel_temporary:
        return
    for value in (body.starts_at, body.ends_at):
        if value and value.tzinfo is not None:
            raise HTTPException(422, "Укажите местное время станции без смещения")
    if body.starts_at and body.ends_at and body.ends_at <= body.starts_at:
        raise HTTPException(422, "Окончание должно быть позже начала")
    if body.temporary_mode and not body.ends_at:
        raise HTTPException(422, "Для замещения укажите время окончания")
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise HTTPException(422, "Дата окончания раньше даты начала")
    if body.dest_type == "external":
        if not body.dest_number or not NUMBER.match(body.dest_number):
            raise HTTPException(422, "Внешний номер: цифры, можно начать с «+»")
        return
    if body.dest_id is None:
        raise HTTPException(422, "Выберите, куда переадресовать")
    if body.dest_type == "ring_group":
        if db.get(RingGroup, body.dest_id) is None:
            raise HTTPException(422, "Нет такой группы вызова")
        return
    target = db.get(Extension, body.dest_id)
    if target is None or target.is_deleted:
        raise HTTPException(422, "Нет такого добавочного")
    for eid in ext_ids:
        if eid == body.dest_id:
            raise HTTPException(422, "Нельзя переадресовать добавочный на него самого")
        if body.condition == "always" and fwd.would_loop(db, eid, body.dest_id):
            raise HTTPException(409, "Получится петля: назначение уже переадресует обратно")


def _exts(db) -> dict[int, Extension]:  # noqa: ANN001
    return {e.id: e for e in db.scalars(select(Extension).where(Extension.is_deleted.is_(False)))}


@router.get("/forwards/catalog")
def forwarding_catalog(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Минимальный справочник для оператора без права просмотра SIP-секретов."""
    return {
        "extensions": [{"id": e.id, "number": e.number, "name": e.name}
                       for e in sorted(_exts(ctx.db).values(), key=lambda e: e.number)],
        "groups": [{"id": g.id, "number": g.number, "name": g.name}
                   for g in ctx.db.scalars(select(RingGroup).order_by(RingGroup.number))],
    }


@router.post("/forwards/preview")
def preview_forwards(body: ForwardCreate, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Проверка без записи, AMI и реального вызова; доступность аппарата не гарантируется."""
    from nodus.callplan import _forward_steps
    from nodus.routing_service import resolve_outbound

    exts = _exts(ctx.db)
    ids = list(dict.fromkeys(body.extension_ids))
    if not ids or any(eid not in exts for eid in ids):
        raise HTTPException(422, "Выберите существующие добавочные")
    items = []
    for eid in ids:
        errors: list[str] = []
        warnings: list[str] = []
        try:
            _check(ctx, [eid], body)
        except HTTPException as exc:
            errors.append(str(exc.detail))
        existing = ctx.db.scalar(select(CallForward).where(
            CallForward.extension_id == eid, CallForward.condition == body.condition))
        if not errors and body.dest_type == "external":
            route = resolve_outbound(ctx.db, exts[eid].number, body.dest_number or "")
            if not route["usable"]:
                (errors if body.enabled else warnings).append(
                    route.get("note", "Нет доступного маршрута"))
            warnings.append("Внешний вызов оплачивается станцией; "
                            "права — от переадресуемого номера")
        elif not errors:
            steps = _forward_steps(ctx.db, exts[eid], body, 0, {eid})
            if not steps:
                (errors if body.enabled else warnings).append(
                    "Назначение не формирует вызов: номер отключён, группа пуста "
                    "или цепочка назначений недоступна")
        if body.condition != "always" and "always" in fwd.active_rules(ctx.db, eid):
            warnings.append("Сейчас включено «Все звонки»: условное правило не используется "
                            "при успешной безусловной переадресации")
        previous = _view(ctx.db, existing, exts, fwd.today(ctx.db)) if existing else None
        items.append({"extension_id": eid, "number": exts[eid].number,
                      "replace": existing is not None,
                      "previous": previous,
                      "errors": errors, "warnings": warnings})
    return {"ok": all(not item["errors"] for item in items), "items": items,
            "note": "Проверены настройки. Регистрация, ответ и слышимость "
                    "требуют контрольного звонка"}


@router.post("/forwards/extension/{eid}/disable")
def disable_extension_forwards(eid: int, ctx: Ctx = Depends(edit)) -> dict[str, int]:
    """Отключить все условия атомарно, сохранив назначения и периоды."""
    exts = _exts(ctx.db)
    if eid not in exts:
        raise HTTPException(404, "Нет такого добавочного")
    rules = [r for r in ctx.db.scalars(select(CallForward).where(
        CallForward.extension_id == eid)) if r.enabled or r.temporary]
    for rule in rules:
        rule.enabled = False
        rule.temporary = None
        rule.updated_by = ctx.user.id
        write_audit(ctx.db, "forward_disabled", user_id=ctx.user.id, object_type="extension",
                    object_id=eid, details=_details(exts[eid], rule), ip=ctx.ip)
    ctx.db.commit()
    return {"count": len(rules)}


@router.get("/forwards")
def list_forwards(
    q: str = "", status: str = "", condition: str = "", ctx: Ctx = Depends(edit)
) -> list[dict[str, Any]]:
    exts = _exts(ctx.db)
    day = fwd.today(ctx.db)
    rows = [_view(ctx.db, r, exts, day) for r in ctx.db.scalars(select(CallForward))]
    rows = [r for r in rows if r["number"]]
    needle = q.strip().lower()
    if needle:
        rows = [r for r in rows if needle in " ".join(
            str(x or "") for x in (r["number"], r["name"], r["target"]["number"],
                                   r["target"]["name"])).lower()]  # fmt: skip
    if status:
        rows = [r for r in rows if r["status"] == status]
    if condition:
        rows = [r for r in rows if r["condition"] == condition]
    rows.sort(key=lambda r: (r["number"], fwd.CONDITION_LABEL[r["condition"]]))
    return rows


@router.post("/forwards", status_code=201)
def create_forwards(body: ForwardCreate, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Ставит одно и то же правило нескольким добавочным (например, на время отпуска)."""
    if body.cancel_temporary:
        raise HTTPException(422, "Отмена замещения доступна только для существующего правила")
    if not body.extension_ids:
        raise HTTPException(422, "Выберите хотя бы один добавочный")
    exts = _exts(ctx.db)
    ids = list(dict.fromkeys(body.extension_ids))
    if any(i not in exts for i in ids):
        raise HTTPException(422, "Нет такого добавочного")
    _check(ctx, ids, body)
    made = 0
    for eid in ids:
        r = ctx.db.scalar(
            select(CallForward).where(
                CallForward.extension_id == eid, CallForward.condition == body.condition
            )
        )
        if r is None:
            r = CallForward(extension_id=eid, condition=body.condition)
            ctx.db.add(r)
            made += 1
        _fill(r, body, ctx)
        ctx.db.flush()
        write_audit(ctx.db, "forward_set", user_id=ctx.user.id, object_type="extension",
                    object_id=eid, details=_details(exts[eid], r), ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"count": len(ids), "created": made}


def _fill(r: CallForward, body: ForwardBody, ctx: Ctx) -> None:
    if body.cancel_temporary:
        r.temporary = None
        r.updated_by = ctx.user.id
        return
    if body.temporary_mode:
        if r.id is None:
            r.dest_type = body.dest_type
            r.enabled = False
        r.temporary = body.model_dump(mode="json", exclude={"condition", "temporary_mode",
                                                   "cancel_temporary"})
        r.updated_by = ctx.user.id
        return
    if not body.enabled:
        r.temporary = None
    r.starts_at, r.ends_at = body.starts_at, body.ends_at
    r.timeout_seconds = body.timeout_seconds
    r.dest_type, r.starts_on, r.ends_on = body.dest_type, body.starts_on, body.ends_on
    r.dest_id = body.dest_id if body.dest_type != "external" else None
    r.dest_number = body.dest_number if body.dest_type == "external" else None
    r.enabled, r.note, r.updated_by = body.enabled, body.note, ctx.user.id


def _details(e: Extension, r: CallForward) -> dict[str, Any]:
    return {"number": e.number, "condition": r.condition, "dest_type": r.dest_type,
            "dest_id": r.dest_id, "dest_number": r.dest_number, "enabled": r.enabled,
            "starts_on": str(r.starts_on) if r.starts_on else None,
            "ends_on": str(r.ends_on) if r.ends_on else None,
            "starts_at": str(r.starts_at) if r.starts_at else None,
            "ends_at": str(r.ends_at) if r.ends_at else None,
            "timeout_seconds": r.timeout_seconds, "temporary": r.temporary}  # fmt: skip


def _get(ctx: Ctx, fid: int) -> CallForward:
    r = ctx.db.get(CallForward, fid)
    if r is None:
        raise HTTPException(404, "Переадресация не найдена")
    return r


@router.put("/forwards/{fid}")
def update_forward(fid: int, body: ForwardBody, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    r = _get(ctx, fid)
    if body.condition != r.condition:
        raise HTTPException(422, "Условие менять нельзя: создайте новое правило")
    _check(ctx, [r.extension_id], body)
    _fill(r, body, ctx)
    exts = _exts(ctx.db)
    details = _details(exts[r.extension_id], r)
    write_audit(ctx.db, "forward_changed", user_id=ctx.user.id, object_type="extension",
                object_id=r.extension_id, details=details, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(ctx.db, r, exts, fwd.today(ctx.db))


@router.delete("/forwards/{fid}")
def delete_forward(fid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    r = _get(ctx, fid)
    e = ctx.db.get(Extension, r.extension_id)
    details = _details(e, r) if e else None
    write_audit(ctx.db, "forward_removed", user_id=ctx.user.id, object_type="extension",
                object_id=r.extension_id, details=details, ip=ctx.ip)  # fmt: skip
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "ok"}
