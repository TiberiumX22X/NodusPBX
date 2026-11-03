"""Журнал звонков (cdr), записи разговоров и журнал доступа к записям."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import Base, IdMixin

DIRECTIONS = ("internal", "inbound", "outbound")
DISPOSITIONS = ("in_progress", "answered", "no_answer", "busy", "failed", "rejected")


class Cdr(IdMixin, Base):
    """Один звонок: пишется службой NodusPBX при начале и дополняется при завершении."""

    __tablename__ = "cdr"
    __table_args__ = (
        CheckConstraint("direction IN ('internal', 'inbound', 'outbound')", name="direction"),
        CheckConstraint(
            "disposition IN ('in_progress', 'answered', 'no_answer', 'busy', 'failed', 'rejected')",
            name="disposition",
        ),
        Index("ix_cdr_started_at", "started_at"),
        Index("ix_cdr_caller", "caller"),
        Index("ix_cdr_callee", "callee"),
        Index("uq_cdr_uniqueid", "uniqueid", unique=True),
        Index("ix_cdr_qos", "started_at", postgresql_where=text("qos_packets IS NOT NULL")),
    )

    uniqueid: Mapped[str | None] = mapped_column(String(64))
    direction: Mapped[str] = mapped_column(String(16))
    caller: Mapped[str] = mapped_column(String(64))
    caller_name: Mapped[str | None] = mapped_column(String(128))
    callee: Mapped[str] = mapped_column(String(64))
    trunk_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("trunks.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    billsec: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    disposition: Mapped[str] = mapped_column(
        String(16), default="in_progress", server_default="in_progress"
    )
    answered_by: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text)
    suspicious: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # переадресация на внешний номер: куда, чей номер переадресован, точно ли ушло туда
    forwarded_to: Mapped[str | None] = mapped_column(String(64))
    forwarded_by: Mapped[str | None] = mapped_column(String(64))
    forwarded_sure: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # качество связи звонящего (RTCP): потери приёма и передачи, %, джиттер и задержка, мс
    qos_loss: Mapped[float | None] = mapped_column(Float)
    qos_rloss: Mapped[float | None] = mapped_column(Float)
    qos_jitter: Mapped[float | None] = mapped_column(Float)
    qos_rtt: Mapped[float | None] = mapped_column(Float)
    qos_packets: Mapped[int | None] = mapped_column(Integer)


class Recording(IdMixin, Base):
    __tablename__ = "recordings"
    __table_args__ = (
        Index("ix_recordings_cdr_id", "cdr_id"),
        Index(
            "ix_recordings_unarchived",
            "id",
            postgresql_where=text("archive_status = 'none' AND deleted_at IS NULL"),
        ),
    )

    cdr_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("cdr.id", ondelete="CASCADE"))
    node: Mapped[str] = mapped_column(String(64))
    path: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sync_status: Mapped[str] = mapped_column(String(16), default="local", server_default="local")
    # внешний архив: none — ещё не отправлена, archived — лежит во внешнем хранилище
    archive_status: Mapped[str] = mapped_column(String(16), default="none", server_default="none")


class RecordingAccessLog(IdMixin, Base):
    """Кто слушал или скачивал запись."""

    __tablename__ = "recording_access_log"
    __table_args__ = (
        CheckConstraint("action IN ('listen', 'download')", name="action"),
        Index("ix_recording_access_log_at", "at"),
    )

    recording_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("recordings.id", ondelete="SET NULL")
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(16))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RecordingTarget(IdMixin, Base):
    """Список политики записи: добавочный или линия (ровно одно из двух полей)."""

    __tablename__ = "recording_targets"
    __table_args__ = (
        CheckConstraint("(extension_id IS NOT NULL) <> (trunk_id IS NOT NULL)", name="one_target"),
        Index("uq_recording_targets_extension", "extension_id", unique=True,
              postgresql_where=text("extension_id IS NOT NULL")),
        Index("uq_recording_targets_trunk", "trunk_id", unique=True,
              postgresql_where=text("trunk_id IS NOT NULL")),
    )  # fmt: skip

    extension_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    trunk_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("trunks.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
