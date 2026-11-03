"""Ограничение частоты неудачных входов с одного адреса (против перебора по разным логинам)."""

from __future__ import annotations

import time
from collections import deque

MAX_FAILURES = 30
WINDOW_SECONDS = 600
MAX_ADDRESSES = 5000

_fails: dict[str, deque[float]] = {}


def _fresh(ip: str, now: float) -> deque[float]:
    q = _fails.setdefault(ip, deque())
    while q and now - q[0] > WINDOW_SECONDS:
        q.popleft()
    return q


def blocked(ip: str | None) -> bool:
    if not ip:
        return False
    return len(_fresh(ip, time.monotonic())) >= MAX_FAILURES


def fail(ip: str | None) -> None:
    if not ip:
        return
    now = time.monotonic()
    if len(_fails) >= MAX_ADDRESSES:
        for k in [k for k, q in _fails.items() if not q or now - q[-1] > WINDOW_SECONDS]:
            del _fails[k]
        if len(_fails) >= MAX_ADDRESSES:
            _fails.clear()
    _fresh(ip, now).append(now)


def reset() -> None:
    _fails.clear()
