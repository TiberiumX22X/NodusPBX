"""Часовой пояс станции: единственное место, где он читается из настроек."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from nodus.settings_store import get_setting


def station_tz(db: Session) -> ZoneInfo:
    """Пояс из настройки `station.timezone`; при неверном значении — UTC."""
    try:
        return ZoneInfo(str(get_setting(db, "station.timezone")))
    except Exception:  # noqa: BLE001 — значение проверяется при сохранении, но работа не должна падать
        return ZoneInfo("UTC")
