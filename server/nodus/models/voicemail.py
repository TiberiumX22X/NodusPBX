"""Голосовая почта: ящики добавочных и оставленные сообщения."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import Base, IdMixin


class VoicemailBox(IdMixin, Base):
    __tablename__ = "voicemail_boxes"

    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE"), unique=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    email: Mapped[str | None] = mapped_column(String(255))
    attach: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    greeting_sound_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sound_files.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class VoicemailMessage(IdMixin, Base):
    __tablename__ = "voicemail_messages"
    __table_args__ = (Index("ix_voicemail_messages_ext", "extension_id", "created_at"),)

    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    caller: Mapped[str] = mapped_column(String(64), default="", server_default="")
    caller_name: Mapped[str] = mapped_column(String(128), default="", server_default="")
    path: Mapped[str] = mapped_column(Text)
    seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    listened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    email_error: Mapped[str | None] = mapped_column(Text)
