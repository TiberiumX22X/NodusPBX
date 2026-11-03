"""Текущее время в UTC. Отдельный модуль, чтобы тесты могли подменять часы."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)
