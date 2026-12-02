"""Собеседники и частота состоявшихся разговоров для отдельного табло."""

import threading
import weakref
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select, union
from sqlalchemy.orm import Session

from nodus import clock, dispatch_live
from nodus.models import Cdr, Extension

PERIOD_DAYS = 7
_lock = threading.Lock()
_usage_cache: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def usage(db: Session) -> dict[str, dict[str, int]]:
    """Completed answered calls, counted once per participant; refreshed once a minute."""
    now, bind = clock.utcnow(), db.get_bind()
    with _lock:
        cached = _usage_cache.get(bind)
        if cached and 0 <= (now - cached[0]).total_seconds() < 60:
            return cached[1]
        calls = select(Cdr.id, Cdr.caller, Cdr.callee, Cdr.answered_by, Cdr.billsec).where(
            Cdr.started_at >= now - timedelta(days=PERIOD_DAYS), Cdr.started_at <= now,
            Cdr.ended_at.is_not(None), Cdr.disposition == "answered",
        ).cte("completed_calls")
        recipient = func.coalesce(func.nullif(calls.c.answered_by, ""), calls.c.callee)
        parties = union(
            select(calls.c.id, calls.c.caller.label("number"), calls.c.billsec),
            select(calls.c.id, recipient.label("number"), calls.c.billsec),
        ).subquery()
        rows = db.execute(
            select(parties.c.number, func.count(), func.sum(parties.c.billsec))
            .join(Extension, Extension.number == parties.c.number)
            .where(Extension.is_deleted.is_(False)).group_by(parties.c.number)
        )
        result = {n: {"calls_7d": int(count), "talk_seconds_7d": int(seconds or 0)}
                  for n, count, seconds in rows}
        _usage_cache[bind] = (now, result)
        return result


def conversations(rows: list[dict[str, str]], board: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One conversation per bridge; preserve multiple simultaneous calls and conferences."""
    names = {b["number"]: b["name"] for b in board}
    bridges: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        if r.get("BridgeId") and r.get("ChannelStateDesc") == "Up":
            bridges.setdefault(r["BridgeId"], []).append(r)
    result = []
    for bridge, channels in sorted(bridges.items()):
        own = {dispatch_live.endpoint(r) for r in channels} & names.keys()
        if not own:
            continue
        parties = [{"number": n, "name": names[n]} for n in sorted(own)]
        if len(parties) == 1:
            number = parties[0]["number"]
            peer = next((r.get("ConnectedLineNum", "") for r in channels
                         if dispatch_live.endpoint(r) == number
                         and r.get("ConnectedLineNum", "") != number
                         and _number(r.get("ConnectedLineNum", ""))), "")
            label = names.get(peer, "Внешний номер") if peer else "Собеседник не определён"
            parties.append({"number": peer, "name": label})
        result.append({"id": bridge, "participants": parties,
                       "seconds": max(dispatch_live._seconds(r.get("Duration", "0"))
                                      for r in channels)})
    return result


def _number(value: str) -> bool:
    from nodus.dispatch_service import NUMBER

    return bool(NUMBER.fullmatch(value))


def enrich(board: list[dict[str, Any]], connections: list[dict[str, Any]],
           stats: dict[str, dict[str, int]]) -> None:
    for b in board:
        b.update(stats.get(b["number"], {"calls_7d": 0, "talk_seconds_7d": 0}))
        peers = {}
        active = 0
        for c in connections:
            if not any(p["number"] == b["number"] for p in c["participants"]):
                continue
            active += 1
            for p in c["participants"]:
                if p["number"] != b["number"]:
                    peers[(p["number"], p["name"])] = p
        b["peers"], b["active_calls"] = list(peers.values()), active
