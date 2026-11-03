"""Система: узлы, настройки, история обновлений, данные установки, предупреждения узла."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin


class Node(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "nodes"
    __table_args__ = (CheckConstraint("role IN ('active', 'standby', 'unknown')", name="role"),)

    name: Mapped[str] = mapped_column(String(64), unique=True)
    address: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16), default="unknown", server_default="unknown")
    version: Mapped[str | None] = mapped_column(String(32))
    replication_status: Mapped[str | None] = mapped_column(String(64))


class Setting(IdMixin, AuditFieldsMixin, Base):
    """Общие настройки: ключ и значение. Ничего не зашивается в код."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(128), unique=True)
    value: Mapped[Any] = mapped_column(JSONB)
    description: Mapped[str | None] = mapped_column(Text)


class BrandLogo(IdMixin, AuditFieldsMixin, Base):
    """Логотип станции (одна строка). Хранится в БД, чтобы попадать в копии и на второй узел."""

    __tablename__ = "brand_logo"

    content: Mapped[bytes] = mapped_column(LargeBinary)
    content_type: Mapped[str] = mapped_column(String(32))
    sha256: Mapped[str] = mapped_column(String(64))


class UpdateHistory(IdMixin, Base):
    __tablename__ = "update_history"

    version: Mapped[str] = mapped_column(String(32))
    node_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("nodes.id", ondelete="SET NULL")
    )
    result: Mapped[str] = mapped_column(String(32))
    rolled_back: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InstallInfo(IdMixin, Base):
    """Одна строка: идентификатор установки и канал обновлений."""

    __tablename__ = "install_info"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    installation_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), server_default=text("gen_random_uuid()")
    )
    update_channel: Mapped[str] = mapped_column(
        String(32), default="stable", server_default="stable"
    )
    installed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NodeAlert(IdMixin, Base):
    """Предупреждения узла. Локальная таблица: не реплицируется."""

    __tablename__ = "node_alerts"

    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    level: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(64))
    message: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StationSecret(IdMixin, AuditFieldsMixin, Base):
    """Секреты станции (пароль хранилища и т. п.): зашифрованы ключом NODUS_SECRET_KEY."""

    __tablename__ = "station_secrets"

    key: Mapped[str] = mapped_column(String(128), unique=True)
    value_enc: Mapped[str] = mapped_column(Text)


class TlsCertificate(IdMixin, Base):
    """Сертификат станции (одна строка): общий для портала и SIP TLS, хранится в базе и
    реплицируется, поэтому после переключения узлов он есть у нового главного."""

    __tablename__ = "tls_certificate"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    cert_pem: Mapped[str | None] = mapped_column(Text)
    chain_pem: Mapped[str | None] = mapped_column(Text)
    key_enc: Mapped[str | None] = mapped_column(Text)
    pending_key_enc: Mapped[str | None] = mapped_column(Text)  # ключ CSR до получения сертификата
    subject: Mapped[str | None] = mapped_column(String(256))
    issuer: Mapped[str | None] = mapped_column(String(256))
    sans: Mapped[str | None] = mapped_column(Text)
    not_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fingerprint: Mapped[str | None] = mapped_column(String(95))
    source: Mapped[str | None] = mapped_column(String(16))
    https_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
