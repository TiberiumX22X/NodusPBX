"""Токены доступа к API для внешних систем (CRM, отчёты). Сам токен не хранится, только хеш."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin

# права, которые вообще можно выдать токену: только чтение и оповещение, без управления
TOKEN_PERMISSIONS = (
    "reports.view",
    "recordings.listen",
    "antifraud.view",
    "paging.send",
    "health.view",
)


class ApiToken(IdMixin, AuditFieldsMixin, Base):
    __tablename__ = "api_tokens"

    name: Mapped[str] = mapped_column(String(128), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))  # начало токена, чтобы узнавать его в списке
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    permissions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    networks: Mapped[list[str]] = mapped_column(JSONB, default=list)  # пусто — с любых адресов
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_ip: Mapped[str | None] = mapped_column(String(64))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


__all__: list[Any] = ["ApiToken", "TOKEN_PERMISSIONS"]
