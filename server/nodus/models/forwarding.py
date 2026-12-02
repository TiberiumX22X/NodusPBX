"""Переадресация добавочных: куда перевести вызов, при каком условии и в какой период."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin

CONDITIONS = ("always", "busy", "no_answer", "unavailable")
DEST_TYPES = ("extension", "ring_group", "external")


class CallForward(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "call_forwards"
    __table_args__ = (
        UniqueConstraint("extension_id", "condition"),
        CheckConstraint(
            "condition IN ('always', 'busy', 'no_answer', 'unavailable')", name="condition"
        ),
        CheckConstraint("dest_type IN ('extension', 'ring_group', 'external')", name="dest_type"),
    )

    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    condition: Mapped[str] = mapped_column(String(16))
    dest_type: Mapped[str] = mapped_column(String(16))
    dest_id: Mapped[int | None] = mapped_column(BigInteger)  # добавочный или группа вызова
    dest_number: Mapped[str | None] = mapped_column(String(32))  # внешний номер
    starts_on: Mapped[date | None] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)  # включительно
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    note: Mapped[str | None] = mapped_column(String(255))

    starts_at: Mapped[datetime | None] = mapped_column(DateTime)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime)
    timeout_seconds: Mapped[int | None] = mapped_column(Integer)
    temporary: Mapped[dict | None] = mapped_column(JSON)
