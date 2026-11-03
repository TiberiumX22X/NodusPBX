"""Центр событий: создание (с повторами), закрытие, подтверждение."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import Event
from nodus.models.events import LEVELS
from nodus.settings_store import get_setting

RANK = {lv: i for i, lv in enumerate(LEVELS)}


def emit(
    db: Session,
    source: str,
    code: str,
    title: str,
    *,
    level: str = "warning",
    details: dict[str, Any] | None = None,
    dedupe_key: str = "",
    node: str | None = None,
) -> Event:
    """Новое событие или повтор открытого с тем же (код, ключ): счётчик +1, уровень не снижается.
    Коммит делает вызывающий."""
    if level not in RANK:
        raise ValueError(f"неизвестный уровень {level}")
    now = clock.utcnow()
    ev = db.scalar(
        select(Event).where(Event.code == code, Event.dedupe_key == dedupe_key,
                            Event.resolved_at.is_(None)).with_for_update()
    )  # fmt: skip
    if ev is not None:
        ev.count += 1
        ev.last_at = now
        if RANK[level] > RANK[ev.level]:
            ev.level = level
            ev.notified_at = None  # стало серьёзнее: сообщить заново
            ev.notify_attempts = 0
        return ev
    ev = Event(at=now, last_at=now, level=level, source=source, code=code, title=title[:500],
               details=details or {}, dedupe_key=dedupe_key[:128], node=node)  # fmt: skip
    db.add(ev)
    db.flush()
    return ev


def resolve(db: Session, code: str, dedupe_key: str = "") -> int:
    """Закрыть открытое событие (причина исчезла). Возвращает число закрытых."""
    res = db.execute(
        update(Event).where(Event.code == code, Event.dedupe_key == dedupe_key,
                            Event.resolved_at.is_(None)).values(resolved_at=clock.utcnow())
    )  # fmt: skip
    return res.rowcount or 0


def acknowledge(db: Session, event_id: int, user_id: int) -> Event | None:
    ev = db.get(Event, event_id)
    if ev is None:
        return None
    if ev.acknowledged_at is None:
        ev.acknowledged_at, ev.acknowledged_by = clock.utcnow(), user_id
    return ev


def purge(db: Session) -> int:
    """Удалить закрытые события старше events.retention_days."""
    days = int(get_setting(db, "events.retention_days"))
    cutoff = clock.utcnow() - timedelta(days=days)
    res = db.execute(
        delete(Event).where(Event.resolved_at.is_not(None), Event.resolved_at < cutoff)
    )
    return res.rowcount or 0


def trunk_event(db: Session, trunk: Any, ok: bool, note: str) -> None:
    """Результат проверки линии: недоступна — событие, снова доступна — закрыть."""
    key = str(trunk.id)
    if ok:
        resolve(db, "trunk_down", key)
    else:
        emit(
            db,
            "trunks",
            "trunk_down",
            f"Линия «{trunk.name}» недоступна: {note}",
            level="error",
            dedupe_key=key,
            details={"trunk": trunk.name, "note": note},
        )
