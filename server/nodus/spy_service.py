"""Прослушивание, подсказка и вмешательство в разговор (ChanSpy через AMI).

Станция звонит на телефон руководителя; когда он отвечает, его подключают к разговору
выбранного добавочного: слушать (его не слышат), подсказка (слышит только сотрудник) или
вмешательство (слышат все). Каждый запуск записывается в журнал действий.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.models import Cdr, Extension, PsContact

MODES = {"listen": "qE", "whisper": "qwE", "barge": "qBE"}
MODE_TITLES = {"listen": "прослушивание", "whisper": "подсказка", "barge": "вмешательство"}
STALE_HOURS = 6


def ami_factory() -> Ami:
    return Ami(*settings_from_env())


class SpyError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def _extension(db: Session, number: str) -> Extension | None:
    return db.scalar(
        select(Extension).where(
            Extension.number == number,
            Extension.is_deleted.is_(False),
            Extension.status == "active",
        )
    )


def check(db: Session, target: str, supervisor: str, mode: str) -> None:
    if mode not in MODES:
        raise SpyError("Режим: listen, whisper или barge", 422)
    if target == supervisor:
        raise SpyError("Нельзя подключиться к собственному разговору", 422)
    if _extension(db, target) is None:
        raise SpyError("Добавочного для прослушивания нет", 422)
    if _extension(db, supervisor) is None:
        raise SpyError("Ваш добавочный не найден или отключён", 422)
    now = clock.utcnow()
    if not db.scalar(
        select(PsContact.id)
        .where(PsContact.endpoint == supervisor, PsContact.expiration_time > int(now.timestamp()))
        .limit(1)
    ):
        raise SpyError("Ваш телефон не в сети: подключитесь и повторите")
    active = db.scalar(
        select(Cdr.id)
        .where(
            Cdr.ended_at.is_(None),
            Cdr.disposition == "in_progress",
            Cdr.started_at > now - timedelta(hours=STALE_HOURS),
            or_(Cdr.caller == target, Cdr.callee == target, Cdr.answered_by == target),
        )
        .limit(1)
    )
    if active is None:
        raise SpyError("У этого добавочного сейчас нет разговора")


async def _start(factory: Callable[[], Ami], target: str, supervisor: str, mode: str) -> bool:
    ami = factory()
    await ami.connect()
    try:
        return await ami.originate_queued(
            Channel=f"PJSIP/{supervisor}", Application="ChanSpy",
            Data=f"PJSIP/{target}-,{MODES[mode]}", CallerID='"Прослушивание" <spy>',
            Timeout=30000,
        )  # fmt: skip
    finally:
        await ami.close()


def start(db: Session, target: str, supervisor: str, mode: str) -> None:
    check(db, target, supervisor, mode)
    try:
        ok = asyncio.run(_start(ami_factory, target, supervisor, mode))
    except AmiError as e:
        raise SpyError(str(e), 503) from e
    if not ok:
        raise SpyError("Asterisk не принял запрос", 503)
