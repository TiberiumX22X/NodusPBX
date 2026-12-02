"""Номерной план: диапазоны, добавочные, группы, пароли SIP."""

from __future__ import annotations

from datetime import datetime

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
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin, SoftDeleteMixin


class NumberRange(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "number_ranges"
    __table_args__ = (
        CheckConstraint(
            "char_length(range_start) = char_length(range_end) AND range_start <= range_end",
            name="order",
        ),
    )

    range_start: Mapped[str] = mapped_column(String(32))
    range_end: Mapped[str] = mapped_column(String(32))
    purpose: Mapped[str | None] = mapped_column(String(128))
    comment: Mapped[str | None] = mapped_column(Text)


class Extension(IdMixin, AuditFieldsMixin, SoftDeleteMixin, Base):
    __tablename__ = "extensions"
    __table_args__ = (
        # номер уникален среди неудалённых; удалённый можно выдать заново
        Index(
            "uq_extensions_number_alive",
            "number",
            unique=True,
            postgresql_where=text("NOT is_deleted"),
        ),
        CheckConstraint("max_registrations >= 1", name="max_registrations_positive"),
    )

    number: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    profile_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dial_profiles.id", ondelete="SET NULL")
    )
    max_registrations: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    srtp_mode: Mapped[str] = mapped_column(String(16), default="off", server_default="off")
    tls_mode: Mapped[str] = mapped_column(String(16), default="off", server_default="off")
    webrtc: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")


class Group(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "groups"
    __table_args__ = (CheckConstraint("kind IN ('division', 'personal')", name="kind"),)

    name: Mapped[str] = mapped_column(String(128))
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("groups.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(16), default="division", server_default="division")
    owner_extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    paging_priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    profile_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dial_profiles.id", ondelete="SET NULL")
    )


class ExtensionGroup(IdMixin, Base):
    __tablename__ = "extension_groups"
    __table_args__ = (UniqueConstraint("extension_id", "group_id"),)

    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    group_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("groups.id", ondelete="CASCADE"))


class ExtensionSecret(IdMixin, Base):
    """Пароли SIP отдельной таблицей, чтобы не попадали в обычные выборки."""

    __tablename__ = "extension_secrets"

    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE"), unique=True
    )
    secret_value: Mapped[str] = mapped_column(Text)  # зашифрованное значение
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DialDirection(IdMixin, AuditFieldsMixin, Base):
    """Направление набора: внутреннее (по диапазонам) или по префиксам номера."""

    __tablename__ = "dial_directions"
    __table_args__ = (
        CheckConstraint("kind IN ('internal', 'prefix')", name="kind"),
        UniqueConstraint("name"),
    )

    name: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(16), default="prefix", server_default="prefix")
    prefixes: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class DialProfile(IdMixin, AuditFieldsMixin, Base):
    """Профиль прав набора: матрица «направление — можно/нельзя» и лимиты."""

    __tablename__ = "dial_profiles"
    __table_args__ = (
        CheckConstraint("max_call_seconds IS NULL OR max_call_seconds > 0", name="max_call"),
        UniqueConstraint("name"),
    )

    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    max_call_seconds: Mapped[int | None] = mapped_column(Integer)


class DialRule(IdMixin, AuditFieldsMixin, Base):
    """Либо клетка матрицы (профиль + направление), либо исключение по префиксу номера.

    Исключение без профиля действует для всех.
    """

    __tablename__ = "dial_rules"
    __table_args__ = (
        CheckConstraint("match_type IN ('prefix', 'exact')", name="match_type"),
        CheckConstraint(
            "(direction_id IS NOT NULL AND pattern IS NULL AND profile_id IS NOT NULL)"
            " OR (direction_id IS NULL AND pattern IS NOT NULL)",
            name="shape",
        ),
        UniqueConstraint("profile_id", "direction_id"),
        Index(
            "uq_dial_rules_exception_profile",
            "profile_id",
            "pattern",
            unique=True,
            postgresql_where=text("direction_id IS NULL AND profile_id IS NOT NULL"),
        ),
        Index(
            "uq_dial_rules_exception_global",
            "pattern",
            unique=True,
            postgresql_where=text("direction_id IS NULL AND profile_id IS NULL"),
        ),
    )

    profile_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dial_profiles.id", ondelete="CASCADE")
    )
    direction_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("dial_directions.id", ondelete="CASCADE")
    )
    pattern: Mapped[str | None] = mapped_column(String(32))
    allow: Mapped[bool] = mapped_column(Boolean)
    match_type: Mapped[str] = mapped_column(String(8), default="prefix", server_default="prefix")
