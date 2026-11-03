"""Очереди обслуживания и голосовые меню (IVR)."""

from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import AuditFieldsMixin, Base, IdMixin

QUEUE_STRATEGIES = ("ringall", "leastrecent", "fewestcalls", "rrmemory", "linear", "random")
QUEUE_FALLBACKS = ("none", "extension", "ring_group")
IVR_DESTS = ("none", "extension", "ring_group", "queue", "ivr", "conference")


class CallQueue(IdMixin, AuditFieldsMixin, Base):
    """Очередь: номер, операторы, порядок вызова, ожидание звонящего и «если никто не ответил»."""

    __tablename__ = "call_queues"
    __table_args__ = (
        CheckConstraint(
            "strategy IN ('ringall', 'leastrecent', 'fewestcalls', 'rrmemory', 'linear', 'random')",
            name="strategy",
        ),
        CheckConstraint("agent_timeout BETWEEN 5 AND 120", name="agent_timeout"),
        CheckConstraint("max_wait BETWEEN 10 AND 7200", name="max_wait"),
        CheckConstraint("max_length BETWEEN 0 AND 500", name="max_length"),
        CheckConstraint("wrapup_seconds BETWEEN 0 AND 600", name="wrapup"),
        CheckConstraint("fallback_type IN ('none', 'extension', 'ring_group')", name="fallback"),
        Index("uq_call_queues_number", "number", unique=True),
        Index("uq_call_queues_name", "name", unique=True),
    )

    number: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    strategy: Mapped[str] = mapped_column(String(16), default="ringall", server_default="ringall")
    agent_timeout: Mapped[int] = mapped_column(Integer, default=20, server_default="20")
    wrapup_seconds: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    max_wait: Mapped[int] = mapped_column(Integer, default=300, server_default="300")
    max_length: Mapped[int] = mapped_column(
        Integer, default=0, server_default="0"
    )  # 0 — без лимита
    announce_position: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    announce_seconds: Mapped[int] = mapped_column(Integer, default=60, server_default="60")
    join_empty: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    fallback_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    fallback_id: Mapped[int | None] = mapped_column(BigInteger)


class CallQueueMember(IdMixin, Base):
    __tablename__ = "call_queue_members"
    __table_args__ = (UniqueConstraint("queue_id", "extension_id"),)

    queue_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("call_queues.id", ondelete="CASCADE")
    )
    extension_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("extensions.id", ondelete="CASCADE")
    )
    penalty: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # приоритет


class IvrMenu(IdMixin, AuditFieldsMixin, Base):
    """Голосовое меню: приветствие, нажатия цифр и действия при ошибке и молчании."""

    __tablename__ = "ivr_menus"
    __table_args__ = (
        CheckConstraint("wait_seconds BETWEEN 2 AND 60", name="wait"),
        CheckConstraint("retries BETWEEN 0 AND 10", name="retries"),
        CheckConstraint("fail_type IN ('none', 'extension', 'ring_group', 'queue')", name="fail"),
        Index("uq_ivr_menus_number", "number", unique=True),
        Index("uq_ivr_menus_name", "name", unique=True),
    )

    number: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(128))
    sound_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("sound_files.id", ondelete="SET NULL")
    )
    wait_seconds: Mapped[int] = mapped_column(Integer, default=5, server_default="5")
    retries: Mapped[int] = mapped_column(Integer, default=2, server_default="2")
    allow_extension_dial: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    fail_type: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    fail_id: Mapped[int | None] = mapped_column(BigInteger)


class IvrOption(IdMixin, Base):
    __tablename__ = "ivr_options"
    __table_args__ = (
        UniqueConstraint("ivr_id", "digit"),
        CheckConstraint("digit ~ '^[0-9*#]$'", name="digit"),
        CheckConstraint(
            "dest_type IN ('none', 'extension', 'ring_group', 'queue', 'ivr', 'conference')",
            name="dest_type",
        ),
    )

    ivr_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("ivr_menus.id", ondelete="CASCADE"))
    digit: Mapped[str] = mapped_column(String(1))
    dest_type: Mapped[str] = mapped_column(String(16))
    dest_id: Mapped[int | None] = mapped_column(BigInteger)


class SoundFile(IdMixin, AuditFieldsMixin, Base):
    """Голосовой файл (приветствие меню): wav 8 кГц, 16 бит, моно; сам файл — в папке звуков."""

    __tablename__ = "sound_files"
    __table_args__ = (Index("uq_sound_files_name", "name", unique=True),)

    name: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))


class MohTrack(IdMixin, Base):
    """Музыка на удержании: голосовой файл в списке воспроизведения (по порядку position)."""

    __tablename__ = "moh_tracks"
    __table_args__ = (UniqueConstraint("sound_id", name="uq_moh_tracks_sound_id"),)

    sound_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sound_files.id", ondelete="RESTRICT")
    )
    position: Mapped[int] = mapped_column(Integer)
