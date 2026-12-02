"""Центр событий: создание (с повторами), закрытие, подтверждение."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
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
    recovery_managed: bool = False,
) -> Event:
    """Повтор текущей проблемы сохраняет ручное закрытие до resolve (восстановления).

    recovery_managed включать только для проверок состояния с парным resolve;
    отдельные новые происшествия не подавляются. Коммит делает вызывающий.
    """
    if level not in RANK:
        raise ValueError(f"неизвестный уровень {level}")
    now = clock.utcnow()
    dedupe_key = dedupe_key[:128]
    ev = db.scalar(
        select(Event).where(Event.code == code, Event.dedupe_key == dedupe_key,
                            or_(Event.resolved_at.is_(None), Event.suppressed.is_(True)))
        .with_for_update()
    )  # fmt: skip
    if ev is not None:
        ev.count += 1
        ev.last_at = now
        ev.title = title[:500]
        ev.details = details or {}
        ev.recovery_managed = ev.recovery_managed or recovery_managed
        if RANK[level] > RANK[ev.level]:
            ev.level = level
            ev.notified_at = None  # стало серьёзнее: сообщить заново
            ev.notify_attempts = 0
        return ev
    ev = Event(at=now, last_at=now, level=level, source=source, code=code, title=title[:500],
               details=details or {}, dedupe_key=dedupe_key, node=node,
               recovery_managed=recovery_managed)  # fmt: skip
    db.add(ev)
    db.flush()
    return ev


def resolve(db: Session, code: str, dedupe_key: str = "") -> int:
    """Закрыть открытое событие (причина исчезла). Возвращает число закрытых."""
    dedupe_key = dedupe_key[:128]
    db.execute(
        update(Event).where(Event.code == code, Event.dedupe_key == dedupe_key,
                            Event.suppressed.is_(True)).values(suppressed=False)
    )
    res = db.execute(
        update(Event).where(Event.code == code, Event.dedupe_key == dedupe_key,
                            Event.resolved_at.is_(None)).values(resolved_at=clock.utcnow())
    )  # fmt: skip
    return res.rowcount or 0


def close(db: Session, ev: Event) -> None:
    """Скрыть текущую проблему до восстановления; разовые события просто закрыть."""
    if ev.resolved_at is None:
        ev.suppressed = ev.recovery_managed
        ev.resolved_at = clock.utcnow()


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
        delete(Event).where(Event.resolved_at.is_not(None), Event.resolved_at < cutoff,
                            Event.suppressed.is_(False))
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
            recovery_managed=True,
        )
