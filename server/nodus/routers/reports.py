"""Отчёты: поля, показатели, предпросмотр, выгрузка и сохранённые отчёты."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from nodus import outbound_stats
from nodus import report_service as rs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import SavedReport

router = APIRouter(prefix="/api/reports", tags=["reports"])
view = require_permission("reports.view")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Spec(BaseModel):
    fields: list[str] = []
    date_from: date | None = None
    date_to: date | None = None
    extension: str | None = None
    group_id: int | None = None
    direction: str | None = None
    disposition: str | None = None
    trunk_id: int | None = None

    def data(self) -> dict[str, Any]:
        return self.model_dump(exclude_none=True)


def _checked(ctx: Ctx, spec: Spec) -> dict[str, Any]:
    try:
        return rs.validate_spec(ctx.db, spec.data())
    except rs.ReportError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/fields")
def fields(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return {
        "fields": [{"id": k, "title": v[0]} for k, v in rs.FIELDS.items()],
        "default": rs.DEFAULT_FIELDS,
    }


@router.post("/run")
def run(spec: Spec, ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return rs.run(ctx.db, _checked(ctx, spec), limit=100)


@router.post("/kpi")
def kpi(spec: Spec, ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return rs.kpi(ctx.db, _checked(ctx, spec))


class ExportIn(Spec):
    format: str = "xlsx"
    title: str = "Отчёт"

    @field_validator("format")
    @classmethod
    def _f(cls, v: str) -> str:
        if v not in ("xlsx", "csv"):
            raise ValueError("Формат: xlsx или csv")
        return v


@router.post("/export")
def export(body: ExportIn, ctx: Ctx = Depends(view)) -> Response:
    data = rs.run(ctx.db, _checked(ctx, body), limit=rs.MAX_ROWS)
    write_audit(ctx.db, "report_exported", user_id=ctx.user.id,
                details={"rows": len(data["rows"]), "format": body.format, "title": body.title},
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    if body.format == "csv":
        return Response(
            rs.to_csv(data["columns"], data["rows"]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="report.csv"'},
        )
    return Response(
        rs.to_xlsx(body.title, data["columns"], data["rows"]),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="report.xlsx"'},
    )


# ---- сохранённые отчёты --------------------------------------------------------------------


class SavedIn(BaseModel):
    name: str
    spec: Spec

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v


def _saved_view(r: SavedReport) -> dict[str, Any]:
    return {"id": r.id, "name": r.name, "spec": r.spec, "updated_at": r.updated_at.isoformat()}


@router.get("/saved")
def saved(ctx: Ctx = Depends(view)) -> list[dict[str, Any]]:
    return [_saved_view(r) for r in ctx.db.scalars(select(SavedReport).order_by(SavedReport.name))]


def _spec_json(ctx: Ctx, spec: Spec) -> dict[str, Any]:
    data = _checked(ctx, spec)
    return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in data.items()}


@router.post("/saved", status_code=201)
def save(body: SavedIn, ctx: Ctx = Depends(view)) -> dict[str, Any]:
    r = SavedReport(name=body.name, spec=_spec_json(ctx, body.spec), created_by=ctx.user.id,
                    updated_by=ctx.user.id)  # fmt: skip
    ctx.db.add(r)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Отчёт с таким названием уже есть") from e
    write_audit(ctx.db, "report_saved", user_id=ctx.user.id, object_type="report",
                object_id=r.id, details={"name": r.name}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _saved_view(r)


@router.put("/saved/{rid}")
def update(rid: int, body: SavedIn, ctx: Ctx = Depends(view)) -> dict[str, Any]:
    r = ctx.db.get(SavedReport, rid)
    if r is None:
        raise HTTPException(404, "Отчёт не найден")
    r.name, r.spec, r.updated_by = body.name, _spec_json(ctx, body.spec), ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Отчёт с таким названием уже есть") from e
    ctx.db.commit()
    return _saved_view(r)


@router.delete("/saved/{rid}")
def delete(rid: int, ctx: Ctx = Depends(view)) -> dict[str, str]:
    r = ctx.db.get(SavedReport, rid)
    if r is None:
        raise HTTPException(404, "Отчёт не найден")
    ctx.db.delete(r)
    ctx.db.commit()
    return {"status": "deleted"}


@router.get("/outbound")
def outbound(
    date_from: date | None = None,
    date_to: date | None = None,
    extension: str = "",
    ctx: Ctx = Depends(view),
) -> dict[str, Any]:
    """Исходящие по направлениям, странам и добавочным; ночь и выходные отдельно."""
    if date_from and date_to and date_to < date_from:
        raise HTTPException(422, "Дата окончания раньше даты начала")
    return outbound_stats.stats(ctx.db, date_from, date_to, extension)
