"""Качество связи: потери, джиттер и задержка по данным RTCP, которые Asterisk отдаёт при отбое.

Учитывается нога звонящего (его телефон или канал оператора связи). Звонки короче MIN_PACKETS
пакетов (около секунды) не учитываются. «Плохой» звонок — любой показатель выше порога
(quality.loss_pct, quality.jitter_ms, quality.rtt_ms). Три плохих звонка одного телефона за час
открывают событие в центре событий.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock, events_service
from nodus.models import Cdr, Extension, Trunk
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

MIN_PACKETS = 50
BAD_CALLS_FOR_EVENT = 3


def parse(raw: str) -> dict[str, float] | None:
    """Строка Asterisk «lp=0;rxjitter=0.001;rxcount=105;…;rlp=0;rtt=0.0» в показатели."""
    if not raw or "=" not in raw:
        return None
    kv: dict[str, float] = {}
    for part in raw.split(";"):
        k, _, v = part.partition("=")
        try:
            kv[k.strip()] = float(v)
        except ValueError:
            continue
    rx, tx = kv.get("rxcount", 0.0), kv.get("txcount", 0.0)
    if rx < MIN_PACKETS:
        return None
    lp, rlp = kv.get("lp", 0.0), kv.get("rlp", 0.0)
    return {
        "loss": round(100 * max(0.0, lp) / (rx + max(0.0, lp)), 2),
        "rloss": round(100 * max(0.0, rlp) / tx, 2) if tx else 0.0,
        "jitter": round(1000 * max(kv.get("rxjitter", 0.0), kv.get("txjitter", 0.0)), 1),
        "rtt": round(1000 * max(0.0, kv.get("rtt", 0.0)), 1),
        "packets": rx,
    }


def store(db: Session, cdr_id: int, raw: str) -> bool:
    q = parse(raw)
    cdr = db.get(Cdr, cdr_id)
    if q is None or cdr is None:
        return False
    cdr.qos_loss, cdr.qos_rloss, cdr.qos_jitter, cdr.qos_rtt = (
        q["loss"], q["rloss"], q["jitter"], q["rtt"])  # fmt: skip
    cdr.qos_packets = int(q["packets"])
    return True


def thresholds(db: Session) -> dict[str, float]:
    return {"loss": float(get_setting(db, "quality.loss_pct")),
            "jitter": float(get_setting(db, "quality.jitter_ms")),
            "rtt": float(get_setting(db, "quality.rtt_ms"))}  # fmt: skip


def is_bad(c: Cdr, t: dict[str, float]) -> bool:
    return bool(
        (c.qos_loss or 0) > t["loss"] or (c.qos_rloss or 0) > t["loss"]
        or (c.qos_jitter or 0) > t["jitter"] or (c.qos_rtt or 0) > t["rtt"]
    )  # fmt: skip


def who_of(c: Cdr) -> str:
    """Чья нога: телефон звонящего или линия оператора связи (для входящих)."""
    if c.direction == "inbound":
        return f"trunk-{c.trunk_id}" if c.trunk_id else "trunk"
    return c.caller


def _names(db: Session) -> dict[str, str]:
    names = {e.number: e.name for e in db.scalars(select(Extension))}
    names.update({f"trunk-{t.id}": t.name for t in db.scalars(select(Trunk))})
    return names


def _avg(xs: list[float]) -> float:
    return round(sum(xs) / len(xs), 2) if xs else 0.0


def report(db: Session, d_from: date, d_to: date) -> dict[str, Any]:
    tz = station_tz(db)
    start = datetime.combine(d_from, time.min, tz)
    end = datetime.combine(d_to + timedelta(days=1), time.min, tz)
    t = thresholds(db)
    names = _names(db)
    rows = db.scalars(
        select(Cdr).where(Cdr.started_at >= start, Cdr.started_at < end,
                          Cdr.qos_packets.is_not(None)).order_by(Cdr.id.desc()).limit(200_000)
    ).all()  # fmt: skip
    per: dict[str, list[Cdr]] = {}
    for c in rows:
        per.setdefault(who_of(c), []).append(c)
    parties = []
    for who, cs in per.items():
        bad = sum(1 for c in cs if is_bad(c, t))
        parties.append({
            "who": who, "name": names.get(who, ""), "kind": "trunk" if who.startswith("trunk")
            else "phone", "calls": len(cs), "bad": bad, "bad_pct": round(100 * bad / len(cs), 1),
            "avg_loss": _avg([c.qos_loss or 0 for c in cs]),
            "max_loss": max((c.qos_loss or 0) for c in cs),
            "avg_jitter": _avg([c.qos_jitter or 0 for c in cs]),
            "max_jitter": max((c.qos_jitter or 0) for c in cs),
            "avg_rtt": _avg([c.qos_rtt or 0 for c in cs]),
            "max_rtt": max((c.qos_rtt or 0) for c in cs),
        })  # fmt: skip
    parties.sort(key=lambda p: (-p["bad"], -p["avg_loss"], p["who"]))
    worst = sorted((c for c in rows if is_bad(c, t)),
                   key=lambda c: (-(c.qos_loss or 0), -(c.qos_jitter or 0)))[:30]  # fmt: skip
    return {
        "date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "thresholds": t,
        "total": {"calls": len(rows), "bad": sum(p["bad"] for p in parties)},
        "parties": parties,
        "worst": [
            {"id": c.id, "at": c.started_at.isoformat(), "who": who_of(c),
             "name": names.get(who_of(c), ""), "caller": c.caller, "callee": c.callee,
             "loss": c.qos_loss, "rloss": c.qos_rloss, "jitter": c.qos_jitter, "rtt": c.qos_rtt,
             "seconds": c.duration_seconds}
            for c in worst
        ],
    }  # fmt: skip


def check(db: Session) -> int:
    """События по телефонам с плохими звонками за последний час; закрытие, когда стало лучше."""
    t = thresholds(db)
    since = clock.utcnow() - timedelta(hours=1)
    rows = db.scalars(select(Cdr).where(Cdr.started_at >= since,
                                        Cdr.qos_packets.is_not(None))).all()  # fmt: skip
    bad: dict[str, int] = {}
    seen: set[str] = set()
    for c in rows:
        w = who_of(c)
        seen.add(w)
        if is_bad(c, t):
            bad[w] = bad.get(w, 0) + 1
    names = _names(db)
    opened = 0
    for w, n in bad.items():
        if n >= BAD_CALLS_FOR_EVENT:
            label = f"{w} {names[w]}".strip() if w in names else w
            events_service.emit(
                db, "quality", "call_quality", f"Плохая связь: {label} ({n} звонков за час)",
                level="warning", dedupe_key=w, details={"who": w, "bad_calls": n, **t},
                recovery_managed=True,
            )  # fmt: skip
            opened += 1
    for w in seen:
        if bad.get(w, 0) < BAD_CALLS_FOR_EVENT:
            events_service.resolve(db, "call_quality", w)
    return opened
