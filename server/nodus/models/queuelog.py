"""Журнал очередей Asterisk (пишет сам Asterisk через realtime) и webhook событий звонков."""

from __future__ import annotations

from datetime import datetime
from typing import Any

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

from nodus.db import Base, IdMixin


class QueueLog(IdMixin, Base):
    __tablename__ = "queue_log"
    __table_args__ = (Index("ix_queue_log_queue_ts", "queuename", "ts"),)

    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    time: Mapped[str | None] = mapped_column(String(26))
    callid: Mapped[str | None] = mapped_column(String(80))
    queuename: Mapped[str | None] = mapped_column(String(80))
    agent: Mapped[str | None] = mapped_column(String(80))
    event: Mapped[str | None] = mapped_column(String(32))
    data1: Mapped[str | None] = mapped_column(String(100))
    data2: Mapped[str | None] = mapped_column(String(100))
    data3: Mapped[str | None] = mapped_column(String(100))
    data4: Mapped[str | None] = mapped_column(String(100))
    data5: Mapped[str | None] = mapped_column(String(100))


class CallWebhook(IdMixin, Base):
    __tablename__ = "call_webhooks"
    __table_args__ = (Index("uq_call_webhooks_name", "name", unique=True),)

    name: Mapped[str] = mapped_column(String(128))
    url: Mapped[str] = mapped_column(Text)
    secret_encrypted: Mapped[str | None] = mapped_column(Text)
    events: Mapped[list[str]] = mapped_column(JSONB, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookOutbox(IdMixin, Base):
    __tablename__ = "webhook_outbox"
    __table_args__ = (
        Index("ix_webhook_outbox_pending", "id", postgresql_where=text("delivered_at IS NULL")),
    )

    hook_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("call_webhooks.id", ondelete="CASCADE")
    )
    event: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SipBan(IdMixin, Base):
    """Заблокированный адрес (подбор пароля SIP); ACL Asterisk собирается из таблицы."""

    __tablename__ = "sip_bans"
    __table_args__ = (
        CheckConstraint("source IN ('auto', 'manual')", name="source"),
        Index("uq_sip_bans_ip", "ip", unique=True),
    )

    ip: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    source: Mapped[str] = mapped_column(String(8), default="auto", server_default="auto")
    failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_account: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Transcript(IdMixin, Base):
    """Текст разговора, полученный из записи. Одна запись — одна расшифровка."""

    __tablename__ = "transcripts"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'done', 'failed')", name="status"),
        Index("uq_transcripts_recording", "recording_id", unique=True),
    )

    recording_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("recordings.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(16), default="done", server_default="done")
    text: Mapped[str] = mapped_column(Text, default="", server_default="")
    seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ResourceSample(IdMixin, Base):
    """Замер памяти, файлов и потоков службы станции (для слежения за утечками)."""

    __tablename__ = "resource_samples"
    __table_args__ = (Index("ix_resource_samples_service_ts", "service", "ts"),)

    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    service: Mapped[str] = mapped_column(String(32))
    rss_kb: Mapped[int] = mapped_column(BigInteger)
    fds: Mapped[int | None] = mapped_column(Integer)
    threads: Mapped[int | None] = mapped_column(Integer)


class PhoneSeen(IdMixin, Base):
    """Когда добавочный последний раз был в сети (по регистрации телефона)."""

    __tablename__ = "phone_seen"
    __table_args__ = (UniqueConstraint("extension_id", name="uq_phone_seen_extension_id"),)

    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FirewallNet(IdMixin, Base):
    """Сеть, которой можно открывать службы станции (правила nftables собираются из таблицы)."""

    __tablename__ = "firewall_nets"
    __table_args__ = (
        Index("uq_firewall_nets_name", "name", unique=True),
        Index("uq_firewall_nets_cidr", "cidr", unique=True),
    )

    name: Mapped[str] = mapped_column(String(64))
    cidr: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
