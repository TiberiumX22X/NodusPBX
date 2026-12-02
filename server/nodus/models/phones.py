"""Телефоны: каталог моделей с шаблонами настройки, устройства по MAC, кнопки BLF."""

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
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin, SoftDeleteMixin


class PhoneModel(IdMixin, AuditFieldsMixin, SoftDeleteMixin, Base):
    """Модель телефона. Новая модель добавляется данными: шаблон хранится в базе."""

    __tablename__ = "phone_models"
    __table_args__ = (
        CheckConstraint("key_count >= 0", name="key_count"),
        Index(
            "uq_phone_models_name_alive",
            "name",
            unique=True,
            postgresql_where=text("NOT is_deleted"),
        ),
    )

    name: Mapped[str] = mapped_column(String(128))
    vendor: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    firmware: Mapped[str | None] = mapped_column(String(64))
    file_name_pattern: Mapped[str] = mapped_column(
        String(128), default="{mac}.cfg", server_default="{mac}.cfg"
    )
    content_type: Mapped[str] = mapped_column(
        String(64), default="text/plain; charset=utf-8", server_default="text/plain; charset=utf-8"
    )
    template_body: Mapped[str] = mapped_column(Text, default="", server_default="")
    key_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    key_layout: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # параметры шаблона: часовой пояс, язык, формат даты, VLAN, пароль администратора (шифр.)
    params: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    firmware_file: Mapped[str | None] = mapped_column(String(255))


class KeyTemplate(IdMixin, AuditFieldsMixin, Base):
    """Набор кнопок BLF для отдела: назначается устройствам, правится в одном месте."""

    __tablename__ = "key_templates"
    __table_args__ = (UniqueConstraint("name"),)

    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)


class KeyTemplateItem(IdMixin, Base):
    __tablename__ = "key_template_items"
    __table_args__ = (
        CheckConstraint("position >= 1", name="position"),
        UniqueConstraint("template_id", "position"),
    )

    template_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("key_templates.id", ondelete="CASCADE")
    )
    position: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(32))
    label: Mapped[str | None] = mapped_column(String(128))
    mode: Mapped[str] = mapped_column(String(16), default="blf", server_default="blf")


class PhoneProfile(IdMixin, AuditFieldsMixin, Base):
    """Общие несекретные параметры аппаратов; личные значения устройства имеют приоритет."""

    __tablename__ = "phone_profiles"
    __table_args__ = (UniqueConstraint("name"),)
    name: Mapped[str] = mapped_column(String(128))
    description: Mapped[str | None] = mapped_column(Text)
    params: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))
    key_template_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("key_templates.id", ondelete="SET NULL")
    )


class Device(IdMixin, AuditFieldsMixin, SoftDeleteMixin, Base):
    """Конкретный аппарат: MAC, модель и номер, на который он настроен."""

    __tablename__ = "devices"
    __table_args__ = (
        Index(
            "uq_devices_mac_alive",
            "mac",
            unique=True,
            postgresql_where=text("NOT is_deleted"),
        ),
        CheckConstraint("mac ~ '^[0-9a-f]{12}$'", name="mac_format"),
    )

    mac: Mapped[str] = mapped_column(String(12))
    model_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("phone_models.id", ondelete="RESTRICT")
    )
    extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="SET NULL")
    )
    extension2_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="SET NULL")
    )
    key_template_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("key_templates.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(Text)
    # модули расширения, подключённые к телефону (до 4, по 40 клавиш у каждого)
    modules: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_fetch_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ip: Mapped[str | None] = mapped_column(String(64))
    firmware: Mapped[str | None] = mapped_column(String(64))
    profile_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("phone_profiles.id", ondelete="SET NULL")
    )
    params: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=text("'{}'::jsonb"))


class DeviceKey(IdMixin, Base):
    """Программируемая кнопка (BLF) на конкретном телефоне."""

    __tablename__ = "device_keys"
    __table_args__ = (
        CheckConstraint("position >= 1", name="position"),
        UniqueConstraint("device_id", "position"),
    )

    device_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("devices.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    number: Mapped[str] = mapped_column(String(32))
    label: Mapped[str | None] = mapped_column(String(128))
    mode: Mapped[str] = mapped_column(String(16), default="blf", server_default="blf")


class DirectoryEntry(IdMixin, AuditFieldsMixin, SoftDeleteMixin, Base):
    """Сотрудник в справочнике: то, что видят телефоны в корпоративной книге."""

    __tablename__ = "directory_entries"
    __table_args__ = (
        Index(
            "uq_directory_entries_ldap_dn",
            "ldap_dn",
            unique=True,
            postgresql_where=text("ldap_dn IS NOT NULL"),
        ),
    )

    full_name: Mapped[str] = mapped_column(String(128))
    position: Mapped[str | None] = mapped_column(String(128))
    department: Mapped[str | None] = mapped_column(String(128))
    extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="SET NULL")
    )
    mobile: Mapped[str | None] = mapped_column(String(32))
    substitute_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("directory_entries.id", ondelete="SET NULL")
    )
    show_on_phones: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # ключ записи во внешнем источнике: DN каталога LDAP или «1c:<ключ>» для 1С
    ldap_dn: Mapped[str | None] = mapped_column(String(512))
    email: Mapped[str | None] = mapped_column(String(254))
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
