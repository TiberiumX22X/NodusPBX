"""Шаблоны, расписание и история приглашений в конференции."""

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import Base, IdMixin


class ConferenceTemplate(IdMixin, Base):
    __tablename__ = "conference_templates"
    name: Mapped[str] = mapped_column(String(128))
    room_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("conference_rooms.id", ondelete="SET NULL")
    )
    member_ids: Mapped[list[int]] = mapped_column(JSONB, default=list)
    muted_member_ids: Mapped[list[int]] = mapped_column(JSONB, default=list, server_default="[]")


class ConferenceSchedule(IdMixin, Base):
    __tablename__ = "conference_schedules"
    __table_args__ = (Index("ix_conference_schedules_due", "enabled", "next_run_at"),)
    template_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conference_templates.id", ondelete="CASCADE")
    )
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recurrence: Mapped[str] = mapped_column(String(16), default="once")
    timezone: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_note: Mapped[str] = mapped_column(Text, default="")


class ConferenceRun(IdMixin, Base):
    __tablename__ = "conference_runs"
    __table_args__ = (Index("ix_conference_runs_started", "started_at"),)
    room_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("conference_rooms.id", ondelete="SET NULL")
    )
    room_number: Mapped[str] = mapped_column(String(32))
    room_name: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(128))
    source: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    state: Mapped[str] = mapped_column(String(16), default="starting")
    note: Mapped[str] = mapped_column(Text, default="")


class ConferenceLeg(Base):
    __tablename__ = "conference_legs"
    cdr_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("cdr.id", ondelete="CASCADE"), primary_key=True
    )
    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conference_runs.id", ondelete="CASCADE"), index=True
    )
    start_muted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
