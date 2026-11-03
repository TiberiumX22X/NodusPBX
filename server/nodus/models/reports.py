"""Сохранённые отчёты: название и условия выгрузки."""

from __future__ import annotations

from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin


class SavedReport(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "saved_reports"
    __table_args__ = (Index("uq_saved_reports_name", "name", unique=True),)

    name: Mapped[str] = mapped_column(String(128))
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_by: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
