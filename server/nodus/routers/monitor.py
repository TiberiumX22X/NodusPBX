"""Мониторинг: кто из добавочных в сети, кто разговаривает, сколько звонков идёт сейчас."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from nodus import clock, outbound_stats, spy_service
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Cdr, Extension, FraudEvent, PsContact
from nodus.stationtime import station_tz

router = APIRouter(prefix="/api", tags=["monitor"])
view = require_permission("reports.view")
monitor_perm = require_permission("calls.monitor")
STALE_HOURS = 6  # звонок без записи об окончании старше этого срока считаем потерянным


_week_cache: dict[str, Any] = {"at": None, "value": None, "key": None}
WEEK_CACHE_SECONDS = 60  # недельные цифры меняются медленно, а снимок уходит часто


def local_day_start(db, now: datetime) -> datetime:  # noqa: ANN001
    """Начало текущих суток (00:00) по времени станции, в UTC."""
    local = now.astimezone(station_tz(db))
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(now.tzinfo)


def week_stats(db, names: dict[str, str]) -> dict[str, Any]:  # noqa: ANN001
    """Звонки с понедельника, пропущенные и пять самых занятых добавочных."""
    now = clock.utcnow()
    at, key = _week_cache["at"], id(db.get_bind())
    if (
        at is not None
        and _week_cache["key"] == key
        and 0 <= (now - at).total_seconds() < WEEK_CACHE_SECONDS
    ):
        return _week_cache["value"]
    day0 = local_day_start(db, now)
    week_start = day0 - timedelta(days=day0.astimezone(station_tz(db)).weekday())
    rows = db.execute(
        select(Cdr.caller, Cdr.callee, Cdr.disposition).where(Cdr.started_at >= week_start)
    ).all()
    busy: dict[str, int] = {}
    for caller, callee, _d in rows:
        for n in {caller, callee}:
            if n in names:
                busy[n] = busy.get(n, 0) + 1
    top = sorted(busy.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    value = {
        "calls_week": len(rows),
        "missed_week": sum(1 for r in rows if r[2] == "no_answer"),
        "top_week": [{"number": n, "name": names[n], "calls": c} for n, c in top],
    }
    _week_cache.update(at=now, value=value, key=key)
    return value


_today_cache: dict[str, Any] = {"at": None, "value": None, "key": None}


def today_stats(db) -> dict[str, Any]:  # noqa: ANN001
    """Сегодня (с 00:00 по времени станции): звонки по часам, пик одновременных, антифрод."""
    now = clock.utcnow()
    at, key = _today_cache["at"], id(db.get_bind())
    if (
        at is not None
        and _today_cache["key"] == key
        and 0 <= (now - at).total_seconds() < WEEK_CACHE_SECONDS
    ):
        return _today_cache["value"]
    day0 = local_day_start(db, now)
    tz = station_tz(db)
    rows = db.execute(
        select(Cdr.started_at, Cdr.ended_at, Cdr.disposition).where(Cdr.started_at >= day0)
    ).all()
    hours = [0] * 24
    edges: list[tuple[datetime, int]] = []
    for started, ended, disp in rows:
        hours[started.astimezone(tz).hour] += 1
        if disp == "rejected":
            continue
        end = ended or now
        if end <= started:
            end = started + timedelta(seconds=1)
        edges += [(started, 1), (end, -1)]
    peak, cur, peak_at = 0, 0, None
    for when, delta in sorted(
        edges, key=lambda e: (e[0], e[1])
    ):  # конец раньше начала в ту же секунду
        cur += delta
        if cur > peak:
            peak, peak_at = cur, when
    events = db.scalar(
        select(func.count()).select_from(FraudEvent).where(FraudEvent.occurred_at >= day0)
    )
    blocked = db.scalar(
        select(func.count())
        .select_from(FraudEvent)
        .where(FraudEvent.occurred_at >= day0, FraudEvent.action.in_(("marked", "rejected")))
    )
    out = {c["id"]: c for c in outbound_stats.stats(db, day0.astimezone(tz).date())["categories"]}
    value = {
        "abroad_today": out["international"]["calls"],
        "premium_today": out["premium"]["calls"],
        "mobile_today": out["mobile"]["calls"],
        "hours_today": hours,
        "peak_today": peak,
        "peak_today_at": peak_at.astimezone(tz).strftime("%H:%M") if peak_at else None,
        "fraud_today": events or 0,
        "fraud_blocked_today": blocked or 0,
    }
    _today_cache.update(at=now, value=value, key=key)
    return value


def snapshot(db) -> dict[str, Any]:  # noqa: ANN001
    now = clock.utcnow()
    contacts: dict[str, list[PsContact]] = {}
    for c in db.scalars(select(PsContact).where(PsContact.expiration_time > int(now.timestamp()))):
        if c.endpoint:
            contacts.setdefault(c.endpoint, []).append(c)
    active = db.scalars(
        select(Cdr)
        .where(
            Cdr.ended_at.is_(None),
            Cdr.disposition == "in_progress",
            Cdr.started_at > now - timedelta(hours=STALE_HOURS),
        )
        .order_by(Cdr.started_at)
    ).all()
    busy = {c.caller for c in active} | {c.callee for c in active}
    exts = []
    for e in db.scalars(
        select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
    ):
        regs = contacts.get(e.number, [])
        if e.status != "active":
            state = "disabled"
        elif not regs:
            state = "offline"
        elif e.number in busy:
            state = "busy"
        else:
            state = "online"
        exts.append(
            {
                "number": e.number,
                "name": e.name,
                "state": state,
                "registrations": len(regs),
                "user_agent": regs[0].user_agent if regs else None,
                "address": regs[0].via_addr if regs else None,
                "contacts": [
                    {
                        "uri": (c.uri or "").replace("sip:", "").split(";")[0],
                        "address": c.via_addr,
                        "user_agent": c.user_agent,
                        "expires_in": max(0, int((c.expiration_time or 0) - now.timestamp())),
                    }
                    for c in sorted(regs, key=lambda c: -(c.expiration_time or 0))
                ],
            }
        )
    since = local_day_start(db, now)
    day = db.execute(
        select(Cdr.disposition, func.count())
        .where(Cdr.started_at >= since)
        .group_by(Cdr.disposition)
    ).all()
    by = dict(day)
    count = lambda s: sum(1 for x in exts if x["state"] == s)  # noqa: E731
    return {
        "summary": {
            "extensions": len(exts),
            "online": count("online") + count("busy"),
            "busy": count("busy"),
            "offline": count("offline"),
            "disabled": count("disabled"),
            "registrations": sum(x["registrations"] for x in exts),
            "calls_now": len(active),
            "calls_today": sum(by.values()),
            "missed_today": by.get("no_answer", 0),
            "rejected_today": by.get("rejected", 0),
            "missed_share_today": (
                round(100 * by.get("no_answer", 0) / sum(by.values())) if by else 0
            ),
            **week_stats(db, {x["number"]: x["name"] for x in exts}),
            **today_stats(db),
        },
        "extensions": exts,
        "calls": [
            {
                "id": c.id,
                "caller": c.caller,
                "callee": c.callee,
                "direction": c.direction,
                "since": c.started_at.isoformat(),
                "seconds": int((now - c.started_at).total_seconds()),
            }
            for c in active
        ],
    }


@router.get("/monitor")
def monitor(ctx: Ctx = Depends(view)) -> dict[str, Any]:
    return snapshot(ctx.db)


class SpyIn(BaseModel):
    target: str
    supervisor: str
    mode: str = "listen"


@router.post("/monitor/spy")
def spy(body: SpyIn, ctx: Ctx = Depends(monitor_perm)) -> dict[str, str]:
    """Звонит на телефон руководителя и подключает его к разговору выбранного добавочного."""
    try:
        spy_service.start(ctx.db, body.target, body.supervisor, body.mode)
    except spy_service.SpyError as e:
        raise HTTPException(e.status, str(e)) from e
    write_audit(ctx.db, "call_monitor_started", user_id=ctx.user.id, object_type="extension",
                object_id=None, details={"target": body.target, "supervisor": body.supervisor,
                "mode": body.mode}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {
        "status": "calling",
        "message": "Ваш телефон сейчас зазвонит: ответьте, чтобы подключиться",
    }
