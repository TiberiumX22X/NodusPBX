"""Антифрод: списки номеров, правила, журнал входящих, лента событий, жалобы."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin


class NumberListEntry(IdMixin, AuditFieldsMixin, Base):
    """Запись чёрного или белого списка: точный номер, префикс (…*) или маска (X — цифра)."""

    __tablename__ = "number_list_entries"
    __table_args__ = (
        CheckConstraint("list_kind IN ('black', 'white')", name="list_kind"),
        CheckConstraint("source IN ('manual', 'file', 'complaint', 'event')", name="source"),
        Index(
            "uq_number_list_entries_unique",
            "list_kind",
            "pattern",
            text("coalesce(scope_group_id, 0)"),
            unique=True,
        ),
    )

    list_kind: Mapped[str] = mapped_column(String(8))
    pattern: Mapped[str] = mapped_column(String(64))
    scope_group_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("groups.id", ondelete="CASCADE")
    )
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16), default="manual", server_default="manual")
    comment: Mapped[str | None] = mapped_column(Text)


class FraudRule(IdMixin, AuditFieldsMixin, Base):
    """Правило антифрода. Окно и порог задаёт администратор; в коде значений нет."""

    __tablename__ = "fraud_rules"
    __table_args__ = (
        CheckConstraint("window_seconds IS NULL OR window_seconds > 0", name="window"),
        CheckConstraint("threshold IS NULL OR threshold > 0", name="threshold"),
    )

    code: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    window_seconds: Mapped[int | None] = mapped_column(Integer)
    threshold: Mapped[int | None] = mapped_column(Integer)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class InboundAttempt(IdMixin, Base):
    """Журнал входящих вызовов для окон правил. Пишет телефонная часть при звонке."""

    __tablename__ = "inbound_attempts"
    __table_args__ = (Index("ix_inbound_attempts_caller_at", "caller", "at"),)

    caller: Mapped[str] = mapped_column(String(64))
    callee: Mapped[str] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    duration_seconds: Mapped[int | None] = mapped_column(Integer)


class FraudEvent(IdMixin, Base):
    __tablename__ = "fraud_events"
    __table_args__ = (
        CheckConstraint("action IN ('observed', 'marked', 'rejected')", name="action"),
        CheckConstraint(
            "resolution IS NULL OR resolution IN ('blacklisted', 'whitelisted')", name="resolution"
        ),
        Index("ix_fraud_events_occurred_at", "occurred_at"),
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    caller: Mapped[str] = mapped_column(String(64))
    callee: Mapped[str] = mapped_column(String(64))
    callee_extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="SET NULL")
    )
    signals: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    action: Mapped[str] = mapped_column(String(16))
    resolution: Mapped[str | None] = mapped_column(String(16))


class FraudComplaint(IdMixin, Base):
    """Жалоба сотрудника «это мошенник»: из нескольких жалоб рождается предложение."""

    __tablename__ = "fraud_complaints"
    __table_args__ = (Index("ix_fraud_complaints_caller", "caller"),)

    caller: Mapped[str] = mapped_column(String(64))
    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class NumberplanRange(IdMixin, Base):
    """Диапазон плана нумерации из реестра Россвязи: код (АВС/DEF) и номера от lo до hi."""

    __tablename__ = "numberplan_ranges"
    __table_args__ = (Index("ix_numberplan_ranges_code_lo", "code", "lo"),)

    code: Mapped[str] = mapped_column(String(3))
    lo: Mapped[int] = mapped_column(Integer)
    hi: Mapped[int] = mapped_column(Integer)
    operator: Mapped[str | None] = mapped_column(String(255))
    region: Mapped[str | None] = mapped_column(String(255))
