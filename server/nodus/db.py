"""Основа работы с БД: базовый класс, общие поля учёта, подключение."""

from __future__ import annotations

import os
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, MetaData, create_engine, func
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class IdMixin:
    """Числовой ключ у каждой таблицы (bigint identity)."""

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)


class AuditFieldsMixin:
    """Поля учёта: когда создано, когда и кем изменено. Время всегда в UTC."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    @declared_attr
    def updated_by(cls) -> Mapped[int | None]:  # noqa: N805
        return mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)


class SoftDeleteMixin:
    """Мягкое удаление: флаг и дата, чтобы не терять историю звонков."""

    is_deleted: Mapped[bool] = mapped_column(default=False, server_default="false")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


def database_url() -> str:
    """Адрес БД берётся только из окружения: без него приложение не стартует."""
    url = os.environ.get("NODUS_DATABASE_URL")
    if not url:
        raise RuntimeError("Не задана переменная окружения NODUS_DATABASE_URL")
    return url


def make_engine(url: str | None = None) -> Engine:
    # pool_pre_ping: после перезапуска PostgreSQL мёртвые соединения заменяются (иначе ошибка 500)
    return create_engine(url or database_url(), future=True, pool_pre_ping=True)


def schema_filter(obj, name, type_, reflected, compare_to):  # noqa: ANN001
    """Для alembic: схему таблиц ps_* ведёт Asterisk (см. миграцию 0010), её не сравниваем."""
    table = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", "")
    return not (str(table).startswith("ps_") or str(table) in ("queues", "queue_members"))
