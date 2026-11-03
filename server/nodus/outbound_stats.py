"""Статистика исходящих звонков по направлениям. Только учёт: запретов и лимитов не вводит."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from nodus import clock, numberplan
from nodus.countries import country_of
from nodus.models import Cdr, Extension
from nodus.stationtime import station_tz

CATEGORIES = {
    "national": "Город и межгород",
    "mobile": "Мобильные",
    "toll_free": "Бесплатные 8-800",
    "premium": "Платные услуги 8-809",
    "international": "За рубеж",
    "other": "Короткие и служебные",
}
FWD_INBOUND = "входящие"  # переадресован внешний вызов: чей номер, неизвестно
NIGHT_FROM, NIGHT_TO = 22, 7  # ночь: с 22:00 до 07:00 по времени станции


def classify(callee: str) -> tuple[str, str]:
    """(направление, страна) по набранному номеру."""
    e = numberplan.canonical(callee)
    if not e:
        return "other", ""
    country = country_of(callee)
    if not e.startswith("+7") or country not in ("", "Россия"):
        return "international", country or "Страна не определена"
    nat = e[2:]
    if nat.startswith("800"):
        return "toll_free", country
    if nat.startswith("809"):
        return "premium", country
    if nat.startswith("9"):
        return "mobile", country
    return "national", country


def _bound(tz: ZoneInfo, d: date, end: bool) -> datetime:
    day = d + timedelta(days=1) if end else d
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)


def is_off_hours(local: datetime) -> bool:
    return local.weekday() >= 5 or local.hour >= NIGHT_FROM or local.hour < NIGHT_TO


def _label(number: str, names: dict[str, str]) -> str:
    if number == FWD_INBOUND:
        return "Переадресованные входящие"
    return names.get(number, "")


def stats(
    db: Session, date_from: date | None = None, date_to: date | None = None, extension: str = ""
) -> dict[str, Any]:
    tz = station_tz(db)
    today = clock.utcnow().astimezone(tz).date()
    date_to = date_to or today
    date_from = date_from or date_to - timedelta(days=29)
    period = (
        Cdr.started_at >= _bound(tz, date_from, False),
        Cdr.started_at < _bound(tz, date_to, True),
    )
    # исходящие и звонки, ушедшие наружу по переадресации (в плане был только внешний номер
    # либо ответил городской канал)
    fwd = (
        Cdr.direction != "outbound",
        Cdr.forwarded_to.is_not(None),
        or_(Cdr.forwarded_sure.is_(True), Cdr.answered_by.like("trunk-%")),
    )
    q = select(Cdr).where(*period, or_(Cdr.direction == "outbound", and_(*fwd)))
    if extension.strip():
        ext = extension.strip()
        own = and_(Cdr.direction == "outbound", Cdr.caller == ext)
        q = q.where(or_(own, Cdr.forwarded_by == ext))
    names = {e.number: e.name for e in db.scalars(select(Extension))}
    cats: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "answered": 0, "seconds": 0})
    countries: dict[str, dict[str, int]] = defaultdict(
        lambda: {"calls": 0, "answered": 0, "seconds": 0}
    )
    per_ext: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "calls": 0,
            "answered": 0,
            "seconds": 0,
            "off_hours": 0,
            "forwarded": 0,
            **{c: 0 for c in CATEGORIES},
        }
    )
    off = {"night": 0, "weekend": 0}
    total = forwarded = 0
    for c in db.scalars(q):
        is_fwd = c.direction != "outbound"
        who = (c.forwarded_by or FWD_INBOUND) if is_fwd else c.caller
        cat, country = classify(c.forwarded_to if is_fwd else c.callee)
        local = c.started_at.astimezone(tz)
        ok = c.disposition == "answered"
        for bucket in (cats[cat], per_ext[who]):
            bucket["calls"] += 1
            bucket["answered"] += ok
            bucket["seconds"] += c.billsec or 0
        per_ext[who][cat] += 1
        if is_fwd:
            per_ext[who]["forwarded"] += 1
            forwarded += 1
        if cat == "international":
            countries[country]["calls"] += 1
            countries[country]["answered"] += ok
            countries[country]["seconds"] += c.billsec or 0
        if is_off_hours(local):
            per_ext[who]["off_hours"] += 1
            off["weekend" if local.weekday() >= 5 else "night"] += 1
        total += 1
    return {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "total": total,
        "forwarded": forwarded,
        "off_hours": off,
        "categories": [
            {"id": k, "title": v, **cats.get(k, {"calls": 0, "answered": 0, "seconds": 0})}
            for k, v in CATEGORIES.items()
        ],
        "countries": sorted(
            ({"country": k, **v} for k, v in countries.items()),
            key=lambda r: (-r["calls"], r["country"]),
        ),
        "extensions": sorted(
            ({"number": k, "name": _label(k, names), **v} for k, v in per_ext.items()),
            key=lambda r: (-r["calls"], r["number"]),
        ),
    }
