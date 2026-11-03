"""Оповещение: запуски (задания) и результат по каждому адресату."""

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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin


class PageJob(IdMixin, Base):
    __tablename__ = "page_jobs"
    __table_args__ = (
        CheckConstraint("mode IN ('sip', 'multicast')", name="mode"),
        CheckConstraint(
            "status IN ('queued', 'running', 'done', 'cancelled', 'failed')", name="status"
        ),
        Index("ix_page_jobs_status", "status"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    sound_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sound_files.id", ondelete="SET NULL")
    )
    sound_name: Mapped[str] = mapped_column(String(128))
    mode: Mapped[str] = mapped_column(String(16))
    audience: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(String(16), default="queued", server_default="queued")
    total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    answered: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    busy: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    no_answer: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    error: Mapped[str | None] = mapped_column(Text)
    # аварийное оповещение: сценарий, вид, приоритет в очереди, повторы для недозвонившихся
    scenario_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("alert_scenarios.id", ondelete="SET NULL")
    )
    scenario_name: Mapped[str | None] = mapped_column(String(128))
    kind: Mapped[str | None] = mapped_column(String(16))
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    repeat_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    repeat_pause: Mapped[int] = mapped_column(Integer, default=30, server_default="30")


class AlertScenario(IdMixin, AuditFieldsMixin, Base):
    """Сценарий аварийного оповещения: кому, что играть, сколько раз, сообщение отбоя."""

    __tablename__ = "alert_scenarios"
    __table_args__ = (
        CheckConstraint("kind IN ('fire', 'emergency', 'drill', 'info')", name="kind"),
        CheckConstraint("mode IN ('sip', 'multicast')", name="mode"),
        CheckConstraint("repeat_count BETWEEN 1 AND 10", name="repeat"),
        CheckConstraint("repeat_pause BETWEEN 5 AND 600", name="pause"),
        Index("uq_alert_scenarios_name", "name", unique=True),
    )

    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16))
    sound_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sound_files.id", ondelete="SET NULL")
    )
    clear_sound_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sound_files.id", ondelete="SET NULL")
    )
    mode: Mapped[str] = mapped_column(String(16), default="sip", server_default="sip")
    group_ids: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default="[]")
    repeat_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    repeat_pause: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    note: Mapped[str | None] = mapped_column(Text)


class PageItem(IdMixin, Base):
    __tablename__ = "page_items"
    __table_args__ = (
        CheckConstraint(
            "result IS NULL OR result IN ('answered', 'busy', 'no_answer', 'failed', 'skipped')",
            name="result",
        ),
        Index("ix_page_items_job_id", "job_id"),
    )

    job_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("page_jobs.id", ondelete="CASCADE"))
    extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="SET NULL")
    )
    number: Mapped[str] = mapped_column(String(32))
    result: Mapped[str | None] = mapped_column(String(16))


class DispatchFavorite(IdMixin, Base):
    """Избранные добавочные диспетчера: свои у каждого пользователя портала."""

    __tablename__ = "dispatch_favorites"
    __table_args__ = (Index("uq_dispatch_favorites_user_number", "user_id", "number", unique=True),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    number: Mapped[str] = mapped_column(String(32))
