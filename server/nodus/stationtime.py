"""Часовой пояс станции: единственное место, где он читается из настроек."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from nodus.settings_store import get_setting


def station_tz(db: Session, *, strict: bool = False) -> ZoneInfo:
    """Пояс станции; UTC при ошибке, strict нужен для диагностики без скрытого fallback."""
    try:
        return ZoneInfo(str(get_setting(db, "station.timezone")))
    except Exception:  # noqa: BLE001 — значение проверяется при сохранении, но работа не должна падать
        if strict:
            raise
        return ZoneInfo("UTC")
