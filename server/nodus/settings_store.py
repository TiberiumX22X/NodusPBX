"""Чтение общих настроек из БД. Значений по умолчанию в коде нет: их задают миграции."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus.models import Setting


class SettingMissing(RuntimeError):
    pass


def get_setting(db: Session, key: str) -> Any:
    row = db.execute(select(Setting.value).where(Setting.key == key)).first()
    if row is None:
        raise SettingMissing(f"Нет настройки {key}")
    return row[0]


def merge_json(db: Session, key: str, **fields: Any) -> None:
    """Дописать поля в служебную настройку-словарь (состояние службы). Нет строки — ничего."""
    row = db.scalar(select(Setting).where(Setting.key == key))
    if row is None:
        return
    row.value = {**(row.value or {}), **fields}
