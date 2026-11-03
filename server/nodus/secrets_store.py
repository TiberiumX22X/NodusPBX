"""Секреты станции в базе (таблица station_secrets), зашифрованные ключом NODUS_SECRET_KEY."""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nodus import security
from nodus.models import StationSecret


def get(db: Session, key: str) -> str | None:
    row = db.scalar(select(StationSecret).where(StationSecret.key == key))
    if row is None:
        return None
    try:
        return security.decrypt(row.value_enc)
    except Exception:  # noqa: BLE001 — чужой ключ шифрования: считаем, что секрета нет
        return None


def has(db: Session, key: str) -> bool:
    return db.scalar(select(StationSecret.id).where(StationSecret.key == key)) is not None


def put(db: Session, key: str, value: str, user_id: int | None = None) -> None:
    row = db.scalar(select(StationSecret).where(StationSecret.key == key))
    enc = security.encrypt(value)
    if row is None:
        db.add(StationSecret(key=key, value_enc=enc, updated_by=user_id))
    else:
        row.value_enc = enc
        row.updated_by = user_id


def drop(db: Session, key: str) -> None:
    db.execute(delete(StationSecret).where(StationSecret.key == key))
