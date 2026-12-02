"""Текущее состояние диспетчера из каналов Asterisk, независимо от задержек CDR."""

import asyncio
import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from nodus.ami import Ami, AmiError

log = logging.getLogger("nodus.dispatch")
_lock = threading.Lock()
_at = 0.0
_rows: list[dict[str, str]] | None = None
_factory: Callable[[], Ami] | None = None
ENDPOINT = re.compile(r"^PJSIP/([+0-9*#]{1,31})-[0-9a-fA-F]+$")


async def _read(factory: Callable[[], Ami]) -> list[dict[str, str]]:
    ami = factory()
    try:
        await ami.connect()
        return await ami.action_list("CoreShowChannels", timeout=2)
    finally:
        await ami.close()


def snapshot(factory: Callable[[], Ami]) -> list[dict[str, str]] | None:
    """One shared snapshot per second; None means unavailable, [] means no calls."""
    global _at, _rows, _factory
    with _lock:
        if _factory is factory and time.monotonic() - _at < 1:
            return _rows
        try:
            _rows = asyncio.run(asyncio.wait_for(_read(factory), timeout=3))
        except (AmiError, OSError, TimeoutError) as e:
            log.warning("Нет актуального состояния диспетчера: %s", e)
            _rows = None
        _at, _factory = time.monotonic(), factory
        return _rows


def endpoint(row: dict[str, str]) -> str:
    match = ENDPOINT.fullmatch(row.get("Channel", ""))
    return match[1] if match else ""


def _seconds(value: str) -> int:
    try:
        parts = list(map(int, value.split(":")))
        return max(0, sum(n * 60**i for i, n in enumerate(reversed(parts))))
    except ValueError:
        return 0


def state(db: Session, ext: str, rows: list[dict[str, str]]) -> dict[str, Any]:
    from nodus import dispatch_service as ds

    board = ds.board(db)
    names = {b["number"]: b["name"] for b in board}
    channels: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        number = endpoint(row)
        if number in names:
            channels[number].append(row)

    def peer(row: dict[str, str], number: str) -> str:
        bridge = row.get("BridgeId")
        if bridge:
            for other in rows:
                if other.get("BridgeId") == bridge and endpoint(other) != number:
                    candidate = endpoint(other) or other.get("CallerIDNum", "")
                    if candidate and candidate != number:
                        return candidate
        for key in ("ConnectedLineNum", "CallerIDNum", "Exten"):
            candidate = row.get(key, "")
            if candidate != number and ds.NUMBER.fullmatch(candidate):
                return candidate
        return ""

    def phase(row: dict[str, str]) -> str:
        if row.get("BridgeId") and row.get("ChannelStateDesc") == "Up":
            return "talking"
        return "ringing" if row.get("ChannelStateDesc") == "Ringing" else "calling"

    for b in board:
        own = channels.get(b["number"], [])
        if b["state"] == "disabled":
            continue
        if own:
            row = min(own, key=lambda r: {"talking": 0, "ringing": 1, "calling": 2}[phase(r)])
            b["state"] = phase(row)
            b["peer"] = peer(row, b["number"])
            b["peer_name"] = names.get(b["peer"], "")
            b["seconds"] = _seconds(row.get("Duration", "0"))
        else:
            b["state"] = "offline" if b["state"] == "offline" else "free"
            b["peer"] = b["peer_name"] = ""
            b["seconds"] = 0
        b["state_title"] = ds.STATE_TITLES[b["state"]]
    calls = []
    for row in channels.get(ext, []):
        number = peer(row, ext)
        calls.append({
            "id": row.get("Uniqueid") or row["Channel"], "channel": row["Channel"],
            "peer": number, "peer_name": names.get(number, ""), "direction": "internal",
            "incoming": row.get("Application") in ("AppDial", "AppDial2"),
            "ringing": phase(row) != "talking", "can_transfer": phase(row) == "talking",
            "seconds": _seconds(row.get("Duration", "0")),
        })
    return {"board": board, "calls": calls, "live": True}
