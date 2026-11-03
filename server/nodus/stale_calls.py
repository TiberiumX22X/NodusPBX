"""Закрытие «зависших» записей журнала: звонок значится идущим, а канала в Asterisk уже нет.

Так бывает с приглашениями в конференцию: если телефон не ответил, вызов не доходит до плана
набора и обработчик завершения не запускается.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.cdr_service import peer_name
from nodus.models import Cdr

MIN_AGE_SECONDS = 60  # молодые записи не трогаем: вызов может ещё соединяться


def close_stale(db: Session, channels: list[dict[str, str]]) -> int:
    """channels — ответ CoreShowChannels. Возвращает, сколько записей закрыто."""
    now = clock.utcnow()
    uniqueids = {c.get("Uniqueid", "") for c in channels} - {""}
    peers = {peer_name(c.get("Channel", "")) for c in channels} - {""}
    rows = db.scalars(
        select(Cdr).where(
            Cdr.ended_at.is_(None),
            Cdr.disposition == "in_progress",
            Cdr.started_at <= now - timedelta(seconds=MIN_AGE_SECONDS),
        )
    ).all()
    closed = 0
    for cdr in rows:
        if cdr.uniqueid in uniqueids or cdr.caller in peers or cdr.callee in peers:
            continue
        cdr.ended_at = now
        cdr.duration_seconds = max(0, int((now - cdr.started_at).total_seconds()))
        cdr.billsec = 0
        cdr.disposition = "no_answer"
        cdr.reason = "вызов не дошёл до разговора"
        closed += 1
    if closed:
        db.flush()
    return closed


async def live_channels(factory: Any) -> list[dict[str, str]]:
    ami = factory()
    await ami.connect()
    try:
        return await ami.action_list("CoreShowChannels")
    finally:
        await ami.close()
