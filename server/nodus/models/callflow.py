"""Обработка вызовов: группы вызова, расписания с праздниками, конференц-комнаты."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin


class RingGroup(IdMixin, AuditFieldsMixin, Base):
    """Группа вызова: один номер, звонок нескольким добавочным по выбранному порядку."""

    __tablename__ = "ring_groups"
    __table_args__ = (
        CheckConstraint("strategy IN ('ringall', 'linear', 'memory')", name="strategy"),
        CheckConstraint("timeout_seconds BETWEEN 5 AND 600", name="timeout"),
        CheckConstraint("fallback_type IN ('none', 'extension', 'ring_group')", name="fallback"),
        Index("uq_ring_groups_number", "number", unique=True),
        Index("uq_ring_groups_name", "name", unique=True),
    )

    number: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    strategy: Mapped[str] = mapped_column(String(16), default="ringall", server_default="ringall")
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=20, server_default="20")
    fallback_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    fallback_id: Mapped[int | None] = mapped_column(BigInteger)
    last_extension_id: Mapped[int | None] = mapped_column(BigInteger)  # для порядка «memory»


class RingGroupMember(IdMixin, Base):
    __tablename__ = "ring_group_members"
    __table_args__ = (UniqueConstraint("ring_group_id", "extension_id"),)

    ring_group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("ring_groups.id", ondelete="CASCADE")
    )
    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class Schedule(IdMixin, AuditFieldsMixin, Base):
    """Рабочие часы по дням недели и календарь праздников; маршрут «в часы» и «вне часов»."""

    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint(
            "main_type IN ('extension', 'ring_group', 'conference', 'queue', 'ivr', 'none')",
            name="main",
        ),
        CheckConstraint(
            "alt_type IN ('extension', 'ring_group', 'conference', 'queue', 'ivr', 'none')",
            name="alt",
        ),
        Index("uq_schedules_name", "name", unique=True),
    )

    name: Mapped[str] = mapped_column(String(128))
    timezone: Mapped[str | None] = mapped_column(String(64))
    hours: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    main_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    main_id: Mapped[int | None] = mapped_column(BigInteger)
    alt_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    alt_id: Mapped[int | None] = mapped_column(BigInteger)


class ScheduleHoliday(IdMixin, Base):
    __tablename__ = "schedule_holidays"
    __table_args__ = (UniqueConstraint("schedule_id", "day"),)

    schedule_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("schedules.id", ondelete="CASCADE")
    )
    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(128))


class ConferenceRoom(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "conference_rooms"
    __table_args__ = (
        CheckConstraint("max_participants BETWEEN 2 AND 500", name="max_participants"),
        Index("uq_conference_rooms_number", "number", unique=True),
    )

    number: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    pin: Mapped[str | None] = mapped_column(String(16))
    max_participants: Mapped[int] = mapped_column(Integer, default=20, server_default="20")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    moderator_pin: Mapped[str | None] = mapped_column(String(16))
    record: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ConferenceModerator(IdMixin, Base):
    """Добавочный, который входит в комнату модератором без PIN."""

    __tablename__ = "conference_moderators"
    __table_args__ = (UniqueConstraint("room_id", "extension_id"),)

    room_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conference_rooms.id", ondelete="CASCADE")
    )
    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )


class ConferenceGroup(IdMixin, Base):
    """Группа участников: вызывается в комнату одной кнопкой."""

    __tablename__ = "conference_groups"
    __table_args__ = (UniqueConstraint("name"),)

    name: Mapped[str] = mapped_column(String(128))


class ConferenceGroupMember(IdMixin, Base):
    __tablename__ = "conference_group_members"
    __table_args__ = (UniqueConstraint("group_id", "extension_id"),)

    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("conference_groups.id", ondelete="CASCADE")
    )
    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    start_muted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
