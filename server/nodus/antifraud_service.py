"""Антифрод: нормализация номеров, списки, правила, решение по входящему вызову.

Порядок: белый список выше всего, затем чёрный список и правила. В режиме наблюдения вызов
только получает метку и событие в ленте; в режиме блокировки вызов отклоняется.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import clock, events_service, numberplan
from nodus import numbering_service as ns
from nodus.models import (
    Extension,
    ExtensionGroup,
    FraudEvent,
    FraudRule,
    Group,
    InboundAttempt,
    NumberListEntry,
    NumberplanRange,
)
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

PATTERN_RE = re.compile(r"^\+?[0-9X]{1,40}\*?$")


def normalize_number(raw: str) -> str:
    """Убирает пробелы, дефисы и скобки; российский 8… и 7… приводит к +7…"""
    v = re.sub(r"[\s\-()]", "", raw.strip()).upper()
    if re.fullmatch(r"8\d{10}", v) or re.fullmatch(r"7\d{10}", v):
        return "+7" + v[1:]
    return v


def normalize_pattern(raw: str) -> str:
    """Шаблон записи списка: цифры, X — любая цифра, * в конце — любое продолжение."""
    v = re.sub(r"[\s\-()]", "", raw.strip()).upper()
    if v.startswith("8") and len(v) > 1:
        v = "+7" + v[1:]
    elif re.fullmatch(r"7[0-9X]{10}", v):
        v = "+" + v
    if not PATTERN_RE.match(v):
        raise ValueError("Номер или маска: цифры, X (любая цифра), * только в конце")
    return v


def pattern_type(pattern: str) -> str:
    if pattern.endswith("*") and "X" not in pattern:
        return "prefix"
    if "X" in pattern or pattern.endswith("*"):
        return "mask"
    return "exact"


def pattern_matches(pattern: str, number: str) -> bool:
    prefix = pattern.endswith("*")
    head = pattern[:-1] if prefix else pattern
    if prefix:
        if len(number) < len(head):
            return False
        number = number[: len(head)]
    elif len(number) != len(head):
        return False
    return all(p == "X" or p == n for p, n in zip(head, number, strict=True))


def _group_chain(db: Session, extension_id: int | None) -> set[int]:
    if extension_id is None:
        return set()
    groups = {g.id: g for g in db.scalars(select(Group))}
    out: set[int] = set()
    for gid in db.scalars(
        select(ExtensionGroup.group_id).where(ExtensionGroup.extension_id == extension_id)
    ):
        while gid is not None and gid not in out:
            out.add(gid)
            gid = groups[gid].parent_id if gid in groups else None
    return out


def lookup_lists(
    db: Session, number: str, extension_id: int | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """Белый список выше чёрного. Просроченные записи и чужие группы не считаются."""
    now = now or clock.utcnow()
    chain = _group_chain(db, extension_id)
    hits: dict[str, NumberListEntry] = {}
    rows = db.scalars(select(NumberListEntry).order_by(NumberListEntry.id))
    for e in rows:
        if e.valid_until is not None and e.valid_until <= now:
            continue
        if e.scope_group_id is not None and e.scope_group_id not in chain:
            continue
        if pattern_matches(e.pattern, number):
            hits.setdefault(e.list_kind, e)
    verdict = "white" if "white" in hits else "black" if "black" in hits else None
    return {"verdict": verdict, "white": hits.get("white"), "black": hits.get("black")}


def observation(db: Session) -> dict[str, Any]:
    from nodus.models import InstallInfo

    mode = get_setting(db, "antifraud.mode")
    days = get_setting(db, "antifraud.observe_days")
    started_raw = get_setting(db, "antifraud.observe_started_at")
    if started_raw:
        started = datetime.fromisoformat(started_raw)
    else:
        started = db.scalar(select(InstallInfo.installed_at)) or clock.utcnow()
    left = max(0, days - (clock.utcnow() - started).days)
    return {
        "mode": mode,
        "observe_days": days,
        "started_at": started.isoformat(),
        "days_left": left if mode == "observe" else None,
    }


# Мягкие сигналы только помечают вызов, даже в режиме блокировки (кроме волны с reject=true).
SOFT_SIGNALS = {"wave", "foreign_number"}
SIGNAL_TITLES = {"foreign_number": "Номер из другой страны (политика «помечать»)"}


class DbRegistry:
    """Реестр Россвязи из БД для numberplan.classify; пустой — работают встроенные коды."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def has_code(self, code: str) -> bool:
        return (
            self.db.scalar(select(NumberplanRange.id).where(NumberplanRange.code == code).limit(1))
            is not None
        )

    def in_ranges(self, code: str, tail: int) -> bool:
        return (
            self.db.scalar(
                select(NumberplanRange.id)
                .where(
                    NumberplanRange.code == code,
                    NumberplanRange.lo <= tail,
                    NumberplanRange.hi >= tail,
                )
                .limit(1)
            )
            is not None
        )


def registry_status(db: Session) -> dict[str, Any]:
    codes = db.scalar(select(func.count(func.distinct(NumberplanRange.code))))
    ranges = db.scalar(select(func.count()).select_from(NumberplanRange))
    return {
        "builtin_codes": len(numberplan.RU_ABC),
        "loaded": bool(ranges),
        "codes": codes,
        "ranges": ranges,
        "loaded_at": get_setting(db, "antifraud.numberplan_loaded_at") or None,
        "files": get_setting(db, "antifraud.numberplan_files") or [],
    }


def classify_number(db: Session, raw: str) -> numberplan.Result:
    return numberplan.classify(raw, DbRegistry(db))


def _rules(db: Session) -> dict[str, FraudRule]:
    return {r.code: r for r in db.scalars(select(FraudRule).where(FraudRule.enabled.is_(True)))}


def _record_event(
    db: Session, caller: str, callee: str, ext: Extension | None, signals: list[str], action: str
) -> FraudEvent:
    ev = FraudEvent(
        occurred_at=clock.utcnow(),
        caller=caller,
        callee=callee,
        callee_extension_id=ext.id if ext else None,
        signals=signals,
        action=action,
    )
    db.add(ev)
    db.flush()
    return ev


def _extension(db: Session, number: str) -> Extension | None:
    return db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )


def on_incoming(
    db: Session, caller_raw: str, callee: str, *, external_line: bool = True
) -> dict[str, Any]:
    """Решение при поступлении вызова: пропустить, пометить или отклонить."""
    now = clock.utcnow()
    caller = normalize_number(caller_raw)
    ext = _extension(db, callee)
    attempt = InboundAttempt(caller=caller, callee=callee, at=now)
    db.add(attempt)
    db.flush()
    lists = lookup_lists(db, caller, ext.id if ext else None, now)
    base = {"attempt_id": attempt.id, "signals": [], "action": "pass", "event_id": None}
    if lists["verdict"] == "white":
        return base
    rules = _rules(db)
    signals: list[str] = []
    if "blacklist" in rules and lists["verdict"] == "black":
        signals.append("blacklist")
    if "spoof_own" in rules and external_line and ns.in_any_range(db, caller_raw.strip()):
        signals.append("spoof_own")
    bad = rules.get("bad_number")
    if bad is not None and external_line:
        res = classify_number(db, caller_raw)
        if not res.valid:
            signals.append("bad_number")
        elif res.kind == "foreign" and (bad.params or {}).get("foreign_policy") == "signal":
            signals.append("foreign_number")
    wave = rules.get("wave")
    if wave is not None and external_line and wave.window_seconds and wave.threshold:
        since = now - timedelta(seconds=wave.window_seconds)
        callers, callees = db.execute(
            select(
                func.count(func.distinct(InboundAttempt.caller)),
                func.count(func.distinct(InboundAttempt.callee)),
            ).where(InboundAttempt.at >= since)
        ).one()
        if callers >= wave.threshold and callees >= int((wave.params or {}).get("min_callees", 1)):
            signals.append("wave")
    for code in ("range_scan", "repeats"):
        r = rules.get(code)
        if r is None or not r.window_seconds or not r.threshold:
            continue
        since = now - timedelta(seconds=r.window_seconds)
        col = (
            func.count(func.distinct(InboundAttempt.callee))
            if code == "range_scan"
            else (func.count())
        )
        n = db.scalar(
            select(col).where(InboundAttempt.caller == caller, InboundAttempt.at >= since)
        )
        if n >= r.threshold:
            signals.append(code)
    if not signals:
        return base
    mode = get_setting(db, "antifraud.mode")
    hard = [x for x in signals if x not in SOFT_SIGNALS]
    if wave is not None and "wave" in signals and (wave.params or {}).get("reject"):
        hard.append("wave")
    action = "rejected" if mode == "enforce" and hard else "marked"
    ev = _record_event(db, caller, callee, ext, signals, action)
    events_service.emit(
        db,
        "antifraud",
        "fraud_call",
        f"Подозрительный входящий от {caller}: {', '.join(signals)}",
        level="warning",
        dedupe_key=caller,
        details={"caller": caller, "callee": callee, "signals": signals, "action": action},
    )
    return {**base, "signals": signals, "action": action, "event_id": ev.id}


OUT_SCOPES = {
    "international": ("international",),
    "intl_premium": ("international", "premium"),
    "paid": ("international", "premium", "mobile"),
}


def on_outbound(db: Session, caller: str, dialled: str) -> dict[str, Any]:
    """Исходящий с добавочного: если за окно он уже сделал разрешённое число вызовов за рубеж
    (и на платные номера, по настройке правила), следующий отклоняется (режим блокировки) или
    только помечается (режим наблюдения). Отклонённые антифродом вызовы в счёт не идут."""
    from nodus import outbound_stats
    from nodus.models import Cdr

    out = {"signals": [], "action": "pass", "event_id": None}
    rule = _rules(db).get("out_burst")
    if rule is None or not rule.window_seconds or not rule.threshold:
        return out
    params = rule.params or {}
    kinds = OUT_SCOPES.get(params.get("scope", "intl_premium"), OUT_SCOPES["intl_premium"])
    if outbound_stats.classify(dialled)[0] not in kinds or caller in (params.get("exempt") or []):
        return out
    since = clock.utcnow() - timedelta(seconds=rule.window_seconds)
    callees = db.scalars(
        select(Cdr.callee)
        .where(
            Cdr.direction == "outbound",
            Cdr.caller == caller,
            Cdr.started_at >= since,
            Cdr.disposition != "rejected",
        )
        .limit(rule.threshold + 1000)
    )
    n = sum(1 for c in callees if outbound_stats.classify(c)[0] in kinds)
    if n < rule.threshold:
        return out
    action = "rejected" if get_setting(db, "antifraud.mode") == "enforce" else "marked"
    ev = _record_event(db, caller, dialled, None, ["out_burst"], action)
    events_service.emit(
        db,
        "antifraud",
        "fraud_outbound",
        f"Добавочный {caller}: {n} вызовов за рубеж и на платные номера за "
        f"{rule.window_seconds // 60} мин (лимит {rule.threshold})",
        level="warning",
        dedupe_key=f"out:{caller}",
        details={"caller": caller, "callee": dialled, "count": n, "action": action},
    )
    return {"signals": ["out_burst"], "action": action, "event_id": ev.id}


def _hour_in(hour: int, start: int, end: int) -> bool:
    if start == end:
        return True
    return start <= hour < end if start < end else hour >= start or hour < end


def on_hangup(db: Session, attempt_id: int, duration_seconds: int) -> dict[str, Any]:
    """Правило «паттерн номера» смотрит на длительность, поэтому проверяется по окончании."""
    attempt = db.get(InboundAttempt, attempt_id)
    if attempt is None:
        return {"signals": [], "action": "pass", "event_id": None}
    attempt.duration_seconds = duration_seconds
    ext = _extension(db, attempt.callee)
    rule = _rules(db).get("pattern")
    out = {"signals": [], "action": "pass", "event_id": None}
    if rule is None:
        return out
    p = rule.params or {}
    patterns = p.get("patterns") or []
    if not patterns or duration_seconds > int(p.get("max_duration", 0)):
        return out
    lists = lookup_lists(db, attempt.caller, ext.id if ext else None, attempt.at)
    if lists["verdict"] == "white":
        return out
    tz = station_tz(db)
    hour = attempt.at.astimezone(tz).hour
    if not _hour_in(hour, int(p.get("hour_from", 0)), int(p.get("hour_to", 0))):
        return out
    if not any(pattern_matches(x, attempt.caller) for x in patterns):
        return out
    ev = _record_event(db, attempt.caller, attempt.callee, ext, ["pattern"], "observed")
    return {"signals": ["pattern"], "action": "observed", "event_id": ev.id}
