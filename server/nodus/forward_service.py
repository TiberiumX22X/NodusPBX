"""Переадресация добавочных: какие правила действуют сегодня и как они читаются в таблице."""

from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import CallForward
from nodus.stationtime import station_tz

CONDITION_LABEL = {
    "always": "Всегда",
    "busy": "Занято",
    "no_answer": "Не отвечает",
    "unavailable": "Недоступен",
}
# статусы вызова Asterisk (DIALSTATUS), при которых условное правило срабатывает
WHEN = {
    "busy": "BUSY",
    "no_answer": "NOANSWER",
    "unavailable": "CHANUNAVAIL|CONGESTION",
}
ORDER = ("busy", "no_answer", "unavailable")


def today(db: Session) -> date:
    try:
        tz = station_tz(db)
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("UTC")
    return clock.utcnow().astimezone(tz).date()


def effective(db: Session, rule):
    """Временное замещение накладывается на исходное правило без фоновой записи."""
    data = rule.temporary
    if not data:
        return rule
    now = clock.utcnow().astimezone(station_tz(db)).replace(tzinfo=None)
    start = datetime.fromisoformat(data["starts_at"]) if data.get("starts_at") else None
    end = datetime.fromisoformat(data["ends_at"])
    if (start is None or now >= start) and now < end:
        values = {col.name: getattr(rule, col.name) for col in rule.__table__.columns}
        values.update(data)
        for name in ("starts_on", "ends_on"):
            values[name] = date.fromisoformat(values[name]) if values.get(name) else None
        for name in ("starts_at", "ends_at"):
            values[name] = datetime.fromisoformat(values[name]) if values.get(name) else None
        return SimpleNamespace(**values)
    return rule


def status(rule: CallForward, day: date, now: datetime | None = None) -> str:
    """off — выключена, scheduled — ещё не началась, ended — закончилась, active — действует."""
    if not rule.enabled:
        return "off"
    if now is not None:
        if rule.starts_at and now < rule.starts_at:
            return "scheduled"
        if rule.ends_at and now >= rule.ends_at:
            return "ended"
    if rule.starts_on and day < rule.starts_on:
        return "scheduled"
    if rule.ends_on and day > rule.ends_on:
        return "ended"
    return "active"


def active_rules(db: Session, extension_id: int) -> dict[str, CallForward]:
    """Действующие сегодня правила добавочного по условию."""
    day = today(db)
    rules = db.scalars(select(CallForward).where(CallForward.extension_id == extension_id))
    now = clock.utcnow().astimezone(station_tz(db)).replace(tzinfo=None)
    effective_rules = [effective(db, r) for r in rules]
    return {r.condition: r for r in effective_rules if status(r, day, now) == "active"}


def target_text(db: Session, rule: CallForward) -> dict[str, Any]:
    """Куда ведёт правило: тип, номер и название для таблицы."""
    from nodus.models import Extension, RingGroup

    if rule.dest_type == "extension":
        e = db.get(Extension, rule.dest_id) if rule.dest_id else None
        return {"number": e.number if e else None, "name": e.name if e else None}
    if rule.dest_type == "ring_group":
        g = db.get(RingGroup, rule.dest_id) if rule.dest_id else None
        return {"number": g.number if g else None, "name": g.name if g else None}
    return {"number": rule.dest_number, "name": None}


def would_loop(db: Session, extension_id: int, dest_id: int | None, limit: int = 10) -> bool:
    """Цепочка безусловных переадресаций из назначения возвращается к самому добавочному."""
    seen = {extension_id}
    cur = dest_id
    for _ in range(limit):
        if cur is None:
            return False
        if cur in seen:
            return True
        seen.add(cur)
        nxt = db.scalar(
            select(CallForward).where(
                CallForward.extension_id == cur,
                CallForward.condition == "always",
                CallForward.enabled.is_(True),
                CallForward.dest_type == "extension",
            )
        )
        cur = nxt.dest_id if nxt else None
    return True
