"""Отчёты по журналу звонков: выбор полей, условия, показатели (KPI) и выгрузка в Excel/CSV."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from xml.sax.saxutils import escape

from sqlalchemy import Select, extract, func, or_, select
from sqlalchemy.orm import Session

from nodus import csvsafe
from nodus.models import Cdr, Extension, ExtensionGroup, Recording, Trunk
from nodus.models.calls import DIRECTIONS, DISPOSITIONS
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

DIR_TITLES = {"internal": "Внутренний", "inbound": "Входящий", "outbound": "Исходящий"}
DISP_TITLES = {
    "in_progress": "Идёт", "answered": "Отвечен", "no_answer": "Не отвечен", "busy": "Занято",
    "failed": "Ошибка", "rejected": "Отклонён",
}  # fmt: skip
MAX_ROWS = 100_000


Getter = Callable[[Cdr, dict[str, Any]], Any]
# поле → (заголовок, как получить значение)
FIELDS: dict[str, tuple[str, Getter]] = {
    "started_at": ("Дата и время", lambda c, x: c.started_at.astimezone(x["tz"]).strftime("%d.%m.%Y %H:%M:%S")),
    "direction": ("Направление", lambda c, x: DIR_TITLES.get(c.direction, c.direction)),
    "caller": ("Откуда", lambda c, x: c.caller),
    "caller_name": ("Имя звонящего", lambda c, x: c.caller_name or ""),
    "callee": ("Куда", lambda c, x: c.callee),
    "answered_by": ("Ответил", lambda c, x: c.answered_by or ""),
    "answered_name": ("Имя ответившего", lambda c, x: x["names"].get(c.answered_by or "", "")),
    "trunk": ("Линия", lambda c, x: x["trunks"].get(c.trunk_id, "")),
    "disposition": ("Итог", lambda c, x: DISP_TITLES.get(c.disposition, c.disposition)),
    "wait_seconds": ("Ожидание ответа, с", lambda c, x: int((c.answered_at - c.started_at).total_seconds()) if c.answered_at else ""),
    "duration_seconds": ("Длительность, с", lambda c, x: c.duration_seconds),
    "billsec": ("Разговор, с", lambda c, x: c.billsec),
    "suspicious": ("Подозрительный", lambda c, x: "да" if c.suspicious else ""),
    "reason": ("Причина отказа", lambda c, x: c.reason or ""),
    "recording": ("Есть запись", lambda c, x: "да" if c.id in x["recs"] else ""),
}  # fmt: skip
DEFAULT_FIELDS = [
    "started_at",
    "direction",
    "caller",
    "callee",
    "answered_by",
    "disposition",
    "billsec",
]


class ReportError(ValueError):
    pass


def validate_spec(db: Session, spec: dict[str, Any]) -> dict[str, Any]:
    fields = spec.get("fields") or DEFAULT_FIELDS
    bad = [f for f in fields if f not in FIELDS]
    if bad:
        raise ReportError("Неизвестное поле отчёта: " + ", ".join(bad))
    if spec.get("direction") and spec["direction"] not in DIRECTIONS:
        raise ReportError("Неизвестное направление")
    if spec.get("disposition") and spec["disposition"] not in DISPOSITIONS:
        raise ReportError("Неизвестный итог звонка")
    lo, hi = spec.get("date_from"), spec.get("date_to")
    if lo and hi and lo > hi:
        raise ReportError("Начало периода позже конца")
    return {**spec, "fields": list(dict.fromkeys(fields))}


def _bound(db: Session, d: date | None, end: bool) -> datetime | None:
    if d is None:
        return None
    day = d + timedelta(days=1) if end else d
    return datetime.combine(day, time.min, tzinfo=station_tz(db)).astimezone(UTC)


def _numbers_of_group(db: Session, group_id: int) -> list[str]:
    return list(
        db.scalars(
            select(Extension.number)
            .join(ExtensionGroup, ExtensionGroup.extension_id == Extension.id)
            .where(ExtensionGroup.group_id == group_id, Extension.is_deleted.is_(False))
        )
    )


def filtered(db: Session, spec: dict[str, Any], stmt: Select | None = None) -> Select:
    stmt = stmt if stmt is not None else select(Cdr)
    lo, hi = _bound(db, spec.get("date_from"), False), _bound(db, spec.get("date_to"), True)
    if lo:
        stmt = stmt.where(Cdr.started_at >= lo)
    if hi:
        stmt = stmt.where(Cdr.started_at < hi)
    nums: list[str] = []
    if spec.get("extension"):
        nums = [spec["extension"]]
    elif spec.get("group_id"):
        nums = _numbers_of_group(db, spec["group_id"]) or ["—"]
    if nums:
        stmt = stmt.where(
            or_(Cdr.caller.in_(nums), Cdr.callee.in_(nums), Cdr.answered_by.in_(nums))
        )
    if spec.get("direction"):
        stmt = stmt.where(Cdr.direction == spec["direction"])
    if spec.get("disposition"):
        stmt = stmt.where(Cdr.disposition == spec["disposition"])
    if spec.get("trunk_id"):
        stmt = stmt.where(Cdr.trunk_id == spec["trunk_id"])
    return stmt


def run(db: Session, spec: dict[str, Any], limit: int = 100) -> dict[str, Any]:
    spec = validate_spec(db, spec)
    stmt = filtered(db, spec)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    page = db.scalars(
        stmt.order_by(Cdr.started_at.desc(), Cdr.id.desc()).limit(min(limit, MAX_ROWS))
    ).all()
    ctx = {
        "tz": station_tz(db),
        "names": {e.number: e.name for e in db.scalars(select(Extension))},
        "trunks": {t.id: t.name for t in db.scalars(select(Trunk))},
        "recs": set(
            db.scalars(
                select(Recording.cdr_id).where(
                    Recording.cdr_id.in_([c.id for c in page]), Recording.deleted_at.is_(None)
                )
            )
        ),
    }
    cols = [{"id": f, "title": FIELDS[f][0]} for f in spec["fields"]]
    rows = [[FIELDS[f][1](c, ctx) for f in spec["fields"]] for c in page]
    return {"columns": cols, "rows": rows, "total": total}


def kpi(db: Session, spec: dict[str, Any]) -> dict[str, Any]:
    spec = validate_spec(db, spec)
    base = filtered(db, spec).subquery()
    tzname = str(get_setting(db, "station.timezone"))
    c = base.c
    row = db.execute(
        select(
            func.count(),
            func.count().filter(c.disposition == "answered"),
            func.count().filter(c.disposition == "no_answer"),
            func.count().filter(c.disposition == "busy"),
            func.count().filter(c.disposition.in_(("failed", "rejected"))),
            func.coalesce(func.sum(c.billsec).filter(c.disposition == "answered"), 0),
            func.avg(c.billsec).filter(c.disposition == "answered"),
            func.avg(func.extract("epoch", c.answered_at - c.started_at)).filter(
                c.answered_at.is_not(None)
            ),
            func.count().filter(
                (c.direction == "inbound")
                & c.answered_at.is_not(None)
                & (func.extract("epoch", c.answered_at - c.started_at) <= 20)
            ),
            func.count().filter(c.direction == "inbound"),
        ).select_from(base)
    ).one()
    total, answered, missed, busy, failed, talk, avg_talk, avg_wait, sl_ok, inbound = row
    by_dir = dict(db.execute(select(c.direction, func.count()).group_by(c.direction)).all())
    local = func.timezone(tzname, c.started_at)
    days = db.execute(
        select(
            func.date(local),
            func.count(),
            func.count().filter(c.disposition == "answered"),
            func.count().filter(c.disposition == "no_answer"),
        )
        .group_by(func.date(local))
        .order_by(func.date(local))
    ).all()
    hours = dict(
        db.execute(
            select(extract("hour", local), func.count()).group_by(extract("hour", local))
        ).all()
    )
    top = db.execute(
        select(c.answered_by, func.count(), func.coalesce(func.sum(c.billsec), 0))
        .where(c.answered_by.is_not(None), c.answered_by != "")
        .group_by(c.answered_by)
        .order_by(func.count().desc(), c.answered_by)
        .limit(10)
    ).all()
    names = {e.number: e.name for e in db.scalars(select(Extension))}
    return {
        "summary": {
            "total": total, "answered": answered, "missed": missed, "busy": busy, "failed": failed,
            "answer_rate": round(100 * answered / total, 1) if total else 0,
            "talk_seconds": int(talk), "avg_talk_seconds": round(float(avg_talk or 0)),
            "avg_wait_seconds": round(float(avg_wait or 0), 1),
            "inbound": inbound, "service_level_20": round(100 * sl_ok / inbound, 1) if inbound else None,
        },
        "by_direction": {d: by_dir.get(d, 0) for d in DIRECTIONS},
        "by_day": [{"day": d.isoformat(), "total": t, "answered": a, "missed": m} for d, t, a, m in days],
        "by_hour": [hours.get(h, 0) for h in range(24)],
        "top_answerers": [
            {"number": n, "name": names.get(n, ""), "calls": k, "talk_seconds": int(s)}
            for n, k, s in top
        ],
    }  # fmt: skip


# ---- выгрузка -------------------------------------------------------------------------------


def to_csv(columns: list[dict[str, str]], rows: list[list[Any]]) -> str:
    out = io.StringIO()
    w = csvsafe.writer(out, delimiter=";")
    w.writerow([c["title"] for c in columns])
    w.writerows(rows)
    return "﻿" + out.getvalue()


def _col(n: int) -> str:
    s = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def to_xlsx(title: str, columns: list[dict[str, str]], rows: list[list[Any]]) -> bytes:
    """Простая книга Excel (одна страница) без сторонних библиотек."""

    def cell(ref: str, v: Any, style: int = 0) -> str:
        if isinstance(v, bool) or v is None or v == "":
            return f'<c r="{ref}" t="inlineStr"><is><t></t></is></c>'
        if isinstance(v, int | float):
            return f'<c r="{ref}" s="{style}"><v>{v}</v></c>'
        return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'

    sheet = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             f'<cols><col min="1" max="{max(1, len(columns))}" width="20" customWidth="1"/></cols>',
             "<sheetData>"]  # fmt: skip
    head = "".join(cell(f"{_col(i)}1", c["title"], 1) for i, c in enumerate(columns))
    sheet.append(f'<row r="1">{head}</row>')
    for r, row in enumerate(rows, start=2):
        cells = "".join(cell(f"{_col(i)}{r}", v) for i, v in enumerate(row))
        sheet.append(f'<row r="{r}">{cells}</row>')
    sheet.append("</sheetData></worksheet>")
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
        "</styleSheet>"
    )
    name = escape(title[:31].replace("/", " ").replace("\\", " ").replace("*", " ")
                  .replace("?", " ").replace("[", " ").replace("]", " ").replace(":", " ") or "Отчёт")  # fmt: skip
    parts = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>"
        ),
        "xl/styles.xml": styles,
        "xl/worksheets/sheet1.xml": "".join(sheet),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in parts.items():
            z.writestr(path, data)
    return buf.getvalue()
