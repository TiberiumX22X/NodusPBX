"""Транки и маршруты: внешние каналы, входящие и исходящие правила."""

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin, SoftDeleteMixin


class Trunk(IdMixin, AuditFieldsMixin, SoftDeleteMixin, Base):
    """Внешний канал: шлюз или SIP-провайдер."""

    __tablename__ = "trunks"
    __table_args__ = (
        Index("uq_trunks_name_alive", "name", unique=True, postgresql_where=text("NOT is_deleted")),
        CheckConstraint("port BETWEEN 1 AND 65535", name="port"),
        CheckConstraint("max_channels >= 1", name="max_channels"),
        CheckConstraint("transport IN ('udp', 'tcp', 'tls')", name="transport"),
    )

    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer, default=5060, server_default="5060")
    transport: Mapped[str] = mapped_column(String(8), default="udp", server_default="udp")
    codecs: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    max_channels: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    auth_user: Mapped[str | None] = mapped_column(String(128))
    auth_password_encrypted: Mapped[str | None] = mapped_column(Text)
    register: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_check_note: Mapped[str | None] = mapped_column(String(255))


class InboundRoute(IdMixin, AuditFieldsMixin, Base):
    """Входящий вызов: номер или маска (X — любая цифра) → добавочный или группа."""

    __tablename__ = "inbound_routes"
    __table_args__ = (
        CheckConstraint(
            "dest_type IN ('extension', 'group', 'ring_group', 'schedule', 'conference',"
            " 'queue', 'ivr')",
            name="dest_type",
        ),
        CheckConstraint(
            "(dest_type = 'extension' AND extension_id IS NOT NULL AND group_id IS NULL"
            " AND dest_id IS NULL)"
            " OR (dest_type = 'group' AND group_id IS NOT NULL AND extension_id IS NULL"
            " AND dest_id IS NULL)"
            " OR (dest_type IN ('ring_group', 'schedule', 'conference', 'queue', 'ivr')"
            " AND dest_id IS NOT NULL"
            " AND extension_id IS NULL AND group_id IS NULL)",
            name="dest_target",
        ),
    )

    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    pattern: Mapped[str] = mapped_column(String(32))
    trunk_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("trunks.id", ondelete="CASCADE")
    )
    dest_type: Mapped[str] = mapped_column(String(16))
    dest_id: Mapped[int | None] = mapped_column(BigInteger)  # группа вызова, расписание, комната
    extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    group_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("groups.id", ondelete="CASCADE")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    comment: Mapped[str | None] = mapped_column(Text)


class OutboundRoute(IdMixin, AuditFieldsMixin, Base):
    """Исходящий вызов: префикс набора → транк (самый длинный префикс побеждает)."""

    __tablename__ = "outbound_routes"
    __table_args__ = (
        CheckConstraint("strip_digits >= 0", name="strip_digits"),
        Index("uq_outbound_routes_prefix", "prefix", unique=True),
    )

    prefix: Mapped[str] = mapped_column(String(32))
    strip_digits: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    add_prefix: Mapped[str] = mapped_column(String(32), default="", server_default="")
    trunk_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("trunks.id", ondelete="RESTRICT"))
    backup_trunk_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("trunks.id", ondelete="SET NULL")
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    comment: Mapped[str | None] = mapped_column(Text)
