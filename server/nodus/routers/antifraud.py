"""Антифрод: правила, лента событий, жалобы и предложения, чёрный и белый списки."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError

from nodus import antifraud_service as af
from nodus import cdr_review, clock, csvsafe, numberplan
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import (
    Cdr,
    Extension,
    FraudComplaint,
    FraudEvent,
    FraudRule,
    Group,
    InboundAttempt,
    NumberListEntry,
    NumberplanRange,
    Recording,
    Setting,
)
from nodus.upload import read_limited

router = APIRouter(prefix="/api", tags=["antifraud"])
view = require_permission("antifraud.view")
manage = require_permission("antifraud.manage")

SOURCES = ("manual", "file", "complaint", "event")


# ---- правила ---------------------------------------------------------------------------------


def _rule_view(r: FraudRule) -> dict[str, Any]:
    return {
        "code": r.code,
        "title": r.title,
        "enabled": r.enabled,
        "window_seconds": r.window_seconds,
        "threshold": r.threshold,
        "params": r.params or {},
    }


@router.get("/antifraud/rules")
def list_rules(ctx: Ctx = Depends(view)) -> list[dict[str, Any]]:
    return [_rule_view(r) for r in ctx.db.scalars(select(FraudRule).order_by(FraudRule.sort_order))]


class RuleIn(BaseModel):
    enabled: bool
    window_seconds: int | None = None
    threshold: int | None = None
    params: dict[str, Any] | None = None

    @field_validator("window_seconds", "threshold")
    @classmethod
    def _pos(cls, v: int | None) -> int | None:
        if v is not None and not 1 <= v <= 31_536_000:
            raise ValueError("Значение: от 1")
        return v


def _check_pattern_params(params: dict[str, Any]) -> dict[str, Any]:
    out = {
        "patterns": [],
        "hour_from": params.get("hour_from", 0),
        "hour_to": params.get("hour_to", 0),
        "max_duration": params.get("max_duration", 0),
    }
    for key, hi in (("hour_from", 23), ("hour_to", 23), ("max_duration", 3600)):
        v = out[key]
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= hi:
            raise HTTPException(422, f"{key}: от 0 до {hi}")
    for raw in params.get("patterns") or []:
        try:
            out["patterns"].append(af.normalize_pattern(str(raw)))
        except ValueError as e:
            raise HTTPException(422, f"{raw}: {e}") from e
    return out


@router.put("/antifraud/rules/{code}")
def update_rule(code: str, body: RuleIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    r = ctx.db.scalar(select(FraudRule).where(FraudRule.code == code))
    if r is None:
        raise HTTPException(404, "Правило не найдено")
    has_window = r.window_seconds is not None
    if has_window and (body.window_seconds is None or body.threshold is None):
        raise HTTPException(422, "Для этого правила нужны окно и порог")
    if code == "pattern":
        r.params = _check_pattern_params(body.params or {})
    elif has_window:
        r.window_seconds, r.threshold = body.window_seconds, body.threshold
    if code == "bad_number":
        pol = (body.params or {}).get("foreign_policy", r.params.get("foreign_policy"))
        if pol not in ("pass", "signal"):
            raise HTTPException(422, "Иностранные номера: pass или signal")
        r.params = {**r.params, "foreign_policy": pol}
    elif code == "wave":
        p = body.params or {}
        mc = p.get("min_callees", r.params.get("min_callees", 1))
        if not isinstance(mc, int) or isinstance(mc, bool) or not 1 <= mc <= 1000:
            raise HTTPException(422, "Разных добавочных: от 1 до 1000")
        r.params = {
            **r.params,
            "min_callees": mc,
            "reject": bool(p.get("reject", r.params.get("reject", False))),
        }
    elif code == "out_burst":
        p = body.params or {}
        scope = p.get("scope", r.params.get("scope", "intl_premium"))
        if scope not in af.OUT_SCOPES:
            raise HTTPException(422, "Что считать: за рубеж, за рубеж и платные или все платные")
        exempt = p.get("exempt", r.params.get("exempt", []))
        if (
            not isinstance(exempt, list)
            or len(exempt) > 100
            or not all(isinstance(x, str) and x.isdigit() and len(x) <= 16 for x in exempt)
        ):
            raise HTTPException(422, "Исключения: номера добавочных цифрами, не больше 100")
        r.params = {**r.params, "scope": scope, "exempt": sorted(set(exempt))}
    r.enabled = body.enabled
    r.updated_by = ctx.user.id
    write_audit(
        ctx.db,
        "fraud_rule_changed",
        user_id=ctx.user.id,
        object_type="fraud_rule",
        object_id=code,
        details={
            "enabled": r.enabled,
            "window": r.window_seconds,
            "threshold": r.threshold,
            "params": r.params if code == "out_burst" else None,
        },  # fmt: skip
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _rule_view(r)


# ---- сводка, лента ---------------------------------------------------------------------------


@router.get("/antifraud/summary")
def summary(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    db = ctx.db
    since = clock.utcnow() - timedelta(days=1)
    events = db.scalar(
        select(func.count()).select_from(FraudEvent).where(FraudEvent.occurred_at >= since)
    )
    marked = db.scalar(
        select(func.count())
        .select_from(FraudEvent)
        .where(FraudEvent.occurred_at >= since, FraudEvent.action.in_(("marked", "rejected")))
    )
    complaints = db.scalar(
        select(func.count()).select_from(FraudComplaint).where(FraudComplaint.created_at >= since)
    )
    return {
        **af.observation(db),
        "suspicious_24h": events,
        "marked_24h": marked,
        "complaints_24h": complaints,
        "list_entries": db.scalar(select(func.count()).select_from(NumberListEntry)),
        "proposals": len(_proposals(ctx)),
    }


@router.post("/antifraud/restart-observation")
def restart_observation(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    row = ctx.db.scalar(select(Setting).where(Setting.key == "antifraud.observe_started_at"))
    row.value = clock.utcnow().isoformat()
    row.updated_by = ctx.user.id
    write_audit(ctx.db, "fraud_observation_restarted", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return af.observation(ctx.db)


def _event_recordings(ctx: Ctx, events: list[FraudEvent]) -> dict[int, int]:
    """Запись разговора для события: звонок с тем же номером и тому же адресату рядом по времени."""
    if not events:
        return {}
    slack = timedelta(minutes=2)
    lo = min(e.occurred_at for e in events) - slack
    hi = max(e.occurred_at for e in events) + slack
    cands = ctx.db.execute(
        select(Cdr.caller, Cdr.callee, Cdr.started_at, Recording.id)
        .join(Recording, Recording.cdr_id == Cdr.id)
        .where(Recording.deleted_at.is_(None), Cdr.started_at >= lo, Cdr.started_at <= hi)
    ).all()
    out: dict[int, int] = {}
    for e in events:
        caller = af.normalize_number(e.caller)
        for c_caller, c_callee, started, rec_id in cands:
            if (
                af.normalize_number(c_caller or "") == caller
                and c_callee == e.callee
                and abs(started - e.occurred_at) <= slack
            ):
                out[e.id] = rec_id
                break
    return out


@router.get("/antifraud/events")
def list_events(
    limit: int = Query(100, ge=1, le=500), ctx: Ctx = Depends(view)
) -> list[dict[str, Any]]:
    titles = {r.code: r.title for r in ctx.db.scalars(select(FraudRule))}
    rows = ctx.db.scalars(
        select(FraudEvent)
        .order_by(FraudEvent.occurred_at.desc(), FraudEvent.id.desc())
        .limit(limit)
    ).all()
    recs = _event_recordings(ctx, list(rows))
    out = []
    for e in rows:
        ext = ctx.db.get(Extension, e.callee_extension_id) if e.callee_extension_id else None
        out.append(
            {
                "id": e.id,
                "occurred_at": e.occurred_at.isoformat(),
                "caller": e.caller,
                "callee": e.callee,
                "callee_name": ext.name if ext else None,
                "signals": [
                    {"code": c, "title": titles.get(c) or af.SIGNAL_TITLES.get(c, c)}
                    for c in e.signals
                ],
                "action": e.action,
                "resolution": e.resolution,
                "recording_id": recs.get(e.id),
            }
        )
    return out


class ResolveIn(BaseModel):
    to: str

    @field_validator("to")
    @classmethod
    def _to(cls, v: str) -> str:
        if v not in ("black", "white"):
            raise ValueError("to: black или white")
        return v


@router.post("/antifraud/events/{eid}/resolve")
def resolve_event(eid: int, body: ResolveIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    e = ctx.db.get(FraudEvent, eid)
    if e is None:
        raise HTTPException(404, "Событие не найдено")
    if e.resolution:
        raise HTTPException(409, "Событие уже обработано")
    _add_entry(ctx, body.to, e.caller, "event", "Из ленты антифрода", None, None)
    e.resolution = "blacklisted" if body.to == "black" else "whitelisted"
    write_audit(
        ctx.db,
        "fraud_event_resolved",
        user_id=ctx.user.id,
        object_type="fraud_event",
        object_id=eid,
        details={"caller": e.caller, "to": body.to},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"status": e.resolution}


# ---- жалобы и предложения --------------------------------------------------------------------


class ComplaintIn(BaseModel):
    caller: str
    extension_id: int

    @field_validator("caller")
    @classmethod
    def _c(cls, v: str) -> str:
        v = af.normalize_number(v)
        if not v or len(v) > 64:
            raise ValueError("Номер звонившего обязателен")
        return v


@router.post("/antifraud/complaints", status_code=201)
def add_complaint(body: ComplaintIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ext = ctx.db.get(Extension, body.extension_id)
    if ext is None or ext.is_deleted:
        raise HTTPException(422, "Нет такого добавочного")
    c = FraudComplaint(caller=body.caller, extension_id=ext.id)
    ctx.db.add(c)
    write_audit(
        ctx.db,
        "fraud_complaint_added",
        user_id=ctx.user.id,
        details={"caller": body.caller, "extension": ext.number},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"id": c.id}


def _proposals(ctx: Ctx) -> list[dict[str, Any]]:
    rule = ctx.db.scalar(select(FraudRule).where(FraudRule.code == "complaints"))
    if rule is None or not rule.enabled or not rule.window_seconds or not rule.threshold:
        return []
    since = clock.utcnow() - timedelta(seconds=rule.window_seconds)
    rows = ctx.db.execute(
        select(FraudComplaint.caller, FraudComplaint.extension_id, FraudComplaint.created_at)
        .where(FraudComplaint.created_at >= since, FraudComplaint.dismissed.is_(False))
        .order_by(FraudComplaint.created_at.desc())
    ).all()
    by_caller: dict[str, dict[str, Any]] = {}
    for caller, ext_id, at in rows:
        d = by_caller.setdefault(caller, {"exts": set(), "last": at})
        d["exts"].add(ext_id)
    out = []
    for caller, d in by_caller.items():
        if len(d["exts"]) < rule.threshold:
            continue
        if af.lookup_lists(ctx.db, caller)["verdict"] is not None:
            continue
        numbers = [
            e.number for e in ctx.db.scalars(select(Extension).where(Extension.id.in_(d["exts"])))
        ]
        out.append(
            {
                "caller": caller,
                "complaints": len(d["exts"]),
                "extensions": sorted(numbers),
                "last": d["last"].isoformat(),
                "window_days": rule.window_seconds // 86400,
            }
        )
    return out


@router.get("/antifraud/proposals")
def list_proposals(ctx: Ctx = Depends(view)) -> list[dict[str, Any]]:
    return _proposals(ctx)


class CallerIn(BaseModel):
    caller: str


@router.post("/antifraud/proposals/accept")
def accept_proposal(body: CallerIn, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    caller = af.normalize_number(body.caller)
    if not any(p["caller"] == caller for p in _proposals(ctx)):
        raise HTTPException(404, "Предложения по этому номеру нет")
    _add_entry(ctx, "black", caller, "complaint", "По жалобам сотрудников", None, None)
    write_audit(ctx.db, "fraud_proposal_accepted", user_id=ctx.user.id,
                details={"caller": caller}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "blacklisted"}


@router.post("/antifraud/proposals/dismiss")
def dismiss_proposal(body: CallerIn, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    caller = af.normalize_number(body.caller)
    for c in ctx.db.scalars(select(FraudComplaint).where(FraudComplaint.caller == caller)):
        c.dismissed = True
    write_audit(ctx.db, "fraud_proposal_dismissed", user_id=ctx.user.id,
                details={"caller": caller}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "dismissed"}


# ---- списки номеров --------------------------------------------------------------------------


def _entry_view(ctx: Ctx, e: NumberListEntry) -> dict[str, Any]:
    g = ctx.db.get(Group, e.scope_group_id) if e.scope_group_id else None
    return {
        "id": e.id,
        "list_kind": e.list_kind,
        "pattern": e.pattern,
        "type": af.pattern_type(e.pattern),
        "source": e.source,
        "scope_group_id": e.scope_group_id,
        "scope": f"Группа «{g.name}»" if g else "Вся станция",
        "valid_until": e.valid_until.isoformat() if e.valid_until else None,
        "comment": e.comment,
    }


def _add_entry(
    ctx: Ctx,
    kind: str,
    raw: str,
    source: str,
    comment: str | None,
    group_id: int | None,
    until: datetime | None,
) -> NumberListEntry:
    try:
        pattern = af.normalize_pattern(raw)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if until is not None and until <= clock.utcnow():
        raise HTTPException(422, "Дата окончания уже прошла")
    if group_id is not None:
        g = ctx.db.get(Group, group_id)
        if g is None:
            raise HTTPException(422, "Нет такой группы")
    e = NumberListEntry(
        list_kind=kind, pattern=pattern, scope_group_id=group_id, valid_until=until,
        source=source, comment=comment or None, updated_by=ctx.user.id,
    )  # fmt: skip
    sp = ctx.db.begin_nested()
    ctx.db.add(e)
    try:
        ctx.db.flush()
        sp.commit()
    except IntegrityError as exc:
        sp.rollback()
        raise HTTPException(409, "Такая запись уже есть в этом списке") from exc
    write_audit(
        ctx.db,
        "number_list_added",
        user_id=ctx.user.id,
        object_type="number_list_entry",
        object_id=e.id,
        details={"list": kind, "pattern": pattern, "source": source},
        ip=ctx.ip,
    )
    return e


class EntryIn(BaseModel):
    list_kind: str
    pattern: str
    scope_group_id: int | None = None
    valid_until: datetime | None = None
    comment: str | None = None

    @field_validator("list_kind")
    @classmethod
    def _k(cls, v: str) -> str:
        if v not in ("black", "white"):
            raise ValueError("Список: black или white")
        return v


@router.get("/number-lists")
def list_entries(
    kind: str | None = None, source: str | None = None, ctx: Ctx = Depends(view)
) -> list[dict[str, Any]]:
    q = select(NumberListEntry).order_by(NumberListEntry.id)
    if kind:
        q = q.where(NumberListEntry.list_kind == kind)
    if source:
        q = q.where(NumberListEntry.source == source)
    return [_entry_view(ctx, e) for e in ctx.db.scalars(q)]


@router.post("/number-lists", status_code=201)
def create_entry(body: EntryIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    until = body.valid_until
    if until is not None and until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    e = _add_entry(ctx, body.list_kind, body.pattern, "manual", body.comment,
                   body.scope_group_id, until)  # fmt: skip
    ctx.db.commit()
    return _entry_view(ctx, e)


@router.delete("/number-lists/{eid}")
def delete_entry(eid: int, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    e = ctx.db.get(NumberListEntry, eid)
    if e is None:
        raise HTTPException(404, "Запись не найдена")
    write_audit(
        ctx.db,
        "number_list_deleted",
        user_id=ctx.user.id,
        object_type="number_list_entry",
        object_id=eid,
        details={"list": e.list_kind, "pattern": e.pattern},
        ip=ctx.ip,
    )
    ctx.db.delete(e)
    ctx.db.commit()
    return {"status": "deleted"}


def _parse_date(s: str) -> datetime:
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, fmt)  # noqa: DTZ007
            return d.replace(hour=23, minute=59, second=59, tzinfo=UTC)
        except ValueError:
            continue
    raise ValueError("дата в формате ДД.ММ.ГГГГ")


class ImportIn(BaseModel):
    list_kind: str
    csv: str
    apply: bool = False


@router.post("/number-lists-import")
def import_entries(body: ImportIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Столбцы: номер;тип;область;действует до;комментарий. Без apply — только проверка."""
    if body.list_kind not in ("black", "white"):
        raise HTTPException(422, "Список: black или white")
    groups = {g.name: g.id for g in ctx.db.scalars(select(Group))}
    rows = list(csv.reader(io.StringIO(body.csv.lstrip("﻿")), delimiter=";"))
    total, applied, errors = 0, 0, []
    types = {"точный": "exact", "префикс": "prefix", "маска": "mask"}
    for line_no, row in enumerate(rows, start=1):
        if not row or not "".join(row).strip():
            continue
        if line_no == 1 and row[0].strip().lower() in ("номер", "number"):
            continue
        total += 1
        row = [c.strip() for c in row] + [""] * 5
        sp = ctx.db.begin_nested()
        try:
            if not row[0]:
                raise ValueError("пустой номер")
            pattern = af.normalize_pattern(row[0])
            if row[1]:
                want = types.get(row[1].lower())
                if want is None:
                    raise ValueError("неизвестный тип записи")
                if want != af.pattern_type(pattern):
                    raise ValueError("тип не совпадает с номером")
            gid = None
            if row[2] and row[2].lower() != "вся станция":
                name = row[2].removeprefix("Группа «").removesuffix("»")
                if name not in groups:
                    raise ValueError(f"нет группы «{name}»")
                gid = groups[name]
            until = _parse_date(row[3]) if row[3] and row[3].lower() != "бессрочно" else None
            if until is not None and until <= clock.utcnow():
                raise ValueError("дата в прошлом")
            _add_entry(ctx, body.list_kind, pattern, "file", row[4], gid, until)
            if body.apply:
                sp.commit()
                applied += 1
            else:
                sp.rollback()
        except (ValueError, HTTPException) as exc:
            sp.rollback()
            msg = exc.detail if isinstance(exc, HTTPException) else str(exc)
            errors.append({"line": line_no, "error": str(msg)})
    ok = total - len(errors)
    if body.apply:
        write_audit(ctx.db, "number_list_imported", user_id=ctx.user.id,
                    details={"list": body.list_kind, "applied": applied, "errors": len(errors)},
                    ip=ctx.ip)  # fmt: skip
        ctx.db.commit()
    else:
        ctx.db.rollback()
    return {"total": total, "ok": ok, "applied": applied, "errors": errors}


@router.get("/number-lists-export.csv")
def export_entries(kind: str = Query(...), ctx: Ctx = Depends(view)) -> Response:
    if kind not in ("black", "white"):
        raise HTTPException(422, "Список: black или white")
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    w.writerow(["номер", "тип", "область", "действует до", "комментарий"])
    names = {"exact": "Точный", "prefix": "Префикс", "mask": "Маска"}
    for e in ctx.db.scalars(
        select(NumberListEntry)
        .where(NumberListEntry.list_kind == kind)
        .order_by(NumberListEntry.id)
    ):
        v = _entry_view(ctx, e)
        # дата в UTC, как при разборе при импорте; иначе она зависит от часового пояса сессии БД
        until = e.valid_until.astimezone(UTC).strftime("%d.%m.%Y") if e.valid_until else "бессрочно"
        w.writerow([e.pattern, names[v["type"]], v["scope"], until, e.comment or ""])
    return Response(
        "﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{kind}list.csv"'},
    )


@router.get("/number-lists-check")
def check_number(
    number: str = Query(...), group_id: int | None = None, ctx: Ctx = Depends(view)
) -> dict[str, Any]:
    n = af.normalize_number(number)
    if not n:
        raise HTTPException(422, "Введите номер")
    ext_id = None
    if group_id is not None:
        from nodus.models import ExtensionGroup

        ext_id = ctx.db.scalar(
            select(ExtensionGroup.extension_id).where(ExtensionGroup.group_id == group_id).limit(1)
        )
    res = af.lookup_lists(ctx.db, n, ext_id)
    return {
        "number": n,
        "verdict": res["verdict"],
        "white": _entry_view(ctx, res["white"]) if res["white"] else None,
        "black": _entry_view(ctx, res["black"]) if res["black"] else None,
    }


# ---- выгрузка по номеру ----------------------------------------------------------------------


@router.get("/antifraud/number-report.csv")
def number_report(number: str = Query(...), ctx: Ctx = Depends(view)) -> Response:
    """Все следы номера: вызовы, события, жалобы. Для заявления в полицию или оператору."""
    n = af.normalize_number(number)
    if not n:
        raise HTTPException(422, "Введите номер")
    db = ctx.db
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    w.writerow(["время UTC", "вид", "кому", "подробности"])
    items: list[tuple[datetime, list[str]]] = []
    for a in db.scalars(select(InboundAttempt).where(InboundAttempt.caller == n)):
        dur = f"{a.duration_seconds} с" if a.duration_seconds is not None else "—"
        items.append((a.at, [a.at.isoformat(), "вызов", a.callee, f"длительность {dur}"]))
    for e in db.scalars(select(FraudEvent).where(FraudEvent.caller == n)):
        items.append((e.occurred_at, [e.occurred_at.isoformat(), "событие", e.callee,
                                      f"{','.join(e.signals)}; {e.action}"]))  # fmt: skip
    for c in db.scalars(select(FraudComplaint).where(FraudComplaint.caller == n)):
        ext = db.get(Extension, c.extension_id)
        items.append((c.created_at, [c.created_at.isoformat(), "жалоба",
                                     ext.number if ext else "", ""]))  # fmt: skip
    for _, row in sorted(items, key=lambda x: x[0]):
        w.writerow(row)
    write_audit(db, "fraud_number_exported", user_id=ctx.user.id, details={"number": n}, ip=ctx.ip)
    db.commit()
    return Response(
        "﻿" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="number-report.csv"'},
    )


# ---- план нумерации и разбор журнала ---------------------------------------------------------

MAX_REGISTRY_BYTES = 64 * 1024 * 1024
MAX_CDR_BYTES = 40 * 1024 * 1024


_body = read_limited


@router.get("/antifraud/numberplan")
def numberplan_status(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return af.registry_status(ctx.db)


@router.post("/antifraud/numberplan")
async def numberplan_upload(
    request: Request,
    name: str = Query("", max_length=200),
    replace: bool = False,
    ctx: Ctx = Depends(manage),  # noqa: B008
) -> dict[str, Any]:
    """Файл реестра Россвязи (ABC-3xx, ABC-4xx, ABC-8xx или DEF-9xx) телом запроса, по одному."""
    data = await _body(request, MAX_REGISTRY_BYTES, "64 МБ")
    rows, bad = numberplan.parse_registry(data)
    if not rows:
        raise HTTPException(422, "В файле нет строк реестра: нужны столбцы «код;от;до;…»")
    db = ctx.db
    if replace:
        db.query(NumberplanRange).delete()
    else:
        db.query(NumberplanRange).filter(NumberplanRange.code.in_({r[0] for r in rows})).delete(
            synchronize_session=False
        )
    for i in range(0, len(rows), 20000):
        db.execute(
            insert(NumberplanRange),
            [
                {"code": c, "lo": lo, "hi": hi, "operator": op or None, "region": reg or None}
                for c, lo, hi, op, reg in rows[i : i + 20000]
            ],
        )
    now = clock.utcnow().isoformat()
    row = db.scalar(select(Setting).where(Setting.key == "antifraud.numberplan_loaded_at"))
    row.value = now
    row.updated_by = ctx.user.id
    frow = db.scalar(select(Setting).where(Setting.key == "antifraud.numberplan_files"))
    shown = (name or "без имени")[:100]
    codes = sorted({r[0] for r in rows})
    keep = [] if replace else [f for f in (frow.value or []) if f.get("name") != shown]
    span = f"{codes[0]}–{codes[-1]}" if len(codes) > 1 else codes[0]
    entry = {"name": shown, "rows": len(rows), "skipped": bad, "at": now, "codes": span}
    frow.value = [*keep, entry]
    frow.updated_by = ctx.user.id
    write_audit(
        db, "numberplan_loaded", user_id=ctx.user.id,
        details={"file": name[:100], "rows": len(rows), "skipped": bad,
                 "replace": replace},
        ip=ctx.ip,
    )  # fmt: skip
    db.commit()
    return {"added": len(rows), "skipped": bad, "file": shown, **af.registry_status(db)}


@router.delete("/antifraud/numberplan")
def numberplan_clear(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    ctx.db.query(NumberplanRange).delete()
    row = ctx.db.scalar(select(Setting).where(Setting.key == "antifraud.numberplan_loaded_at"))
    row.value = ""
    row.updated_by = ctx.user.id
    frow = ctx.db.scalar(select(Setting).where(Setting.key == "antifraud.numberplan_files"))
    frow.value = []
    frow.updated_by = ctx.user.id
    write_audit(ctx.db, "numberplan_cleared", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return af.registry_status(ctx.db)


@router.get("/antifraud/numberplan/check")
def numberplan_check(number: str = Query(..., max_length=64), ctx: Ctx = Depends(view)) -> Any:
    r = af.classify_number(ctx.db, number)
    return {
        "e164": r.e164,
        "kind": r.kind,
        "valid": r.valid,
        "reason": r.reason,
        "country": r.country,
    }


@router.post("/antifraud/cdr-review")
async def cdr_review_upload(
    request: Request,
    name: str = Query("", max_length=200),
    ctx: Ctx = Depends(view),  # noqa: B008
) -> dict[str, Any]:
    """Ничего не блокирует и не записывает: только показывает, что нашли бы правила."""
    data = await _body(request, MAX_CDR_BYTES, "40 МБ")
    wave = ctx.db.scalar(select(FraudRule).where(FraudRule.code == "wave"))
    kw: dict[str, Any] = {}
    if wave is not None and wave.threshold:
        kw["wave_calls"] = max(2, wave.threshold // 2)
        kw["wave_callees"] = int((wave.params or {}).get("min_callees", 6))
        kw["window_seconds"] = wave.window_seconds or 900
    try:
        out = cdr_review.review(data, af.DbRegistry(ctx.db), **kw)
    except cdr_review.ReviewError as e:
        raise HTTPException(422, str(e)) from e
    write_audit(
        ctx.db, "fraud_cdr_reviewed", user_id=ctx.user.id,
        details={"file": name[:100], "total": out["total"]}, ip=ctx.ip,
    )  # fmt: skip
    ctx.db.commit()
    return out
