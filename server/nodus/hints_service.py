"""Подсказки состояния (hints) для кнопок BLF.

Телефон подписывается на состояние номера (SUBSCRIBE), а Asterisk отвечает только на номера,
у которых в диалплане есть hint. Файл со списком hint'ов ведёт эта служба: по строке на каждый
действующий добавочный. Файл подключён в [from-internal] (`#include nodus_hints.conf`). После
изменения диалплан перечитывается командой `dialplan reload`; подписки телефонов переживают её.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus.ami import Ami
from nodus.models import Extension

log = logging.getLogger("nodus.hints")
NUMBER = re.compile(r"^[0-9*#]{1,32}$")
HEADER = "; Подсказки BLF: файл ведёт NodusPBX, вручную не править\n"
_applied: dict[str, str] = {}


def hints_path() -> str:
    return os.environ.get("NODUS_HINTS_FILE", "/etc/asterisk/nodus_hints.conf")


def render(db: Session) -> str:
    numbers = db.scalars(
        select(Extension.number)
        .where(Extension.is_deleted.is_(False), Extension.status == "active")
        .order_by(Extension.number)
    )
    lines = [HEADER]
    for n in numbers:
        if NUMBER.match(n):
            lines.append(f"exten => {n},hint,PJSIP/{n}\n")
    return "".join(lines)


def write(db: Session) -> str:
    """Записать файл, если текст изменился; вернуть актуальный текст."""
    text = render(db)
    path = hints_path()
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return text
    except OSError:
        pass
    # Пишем на месте, без временного файла: каталог /etc/asterisk пользователю nodus недоступен,
    # а сам файл создаёт asterisk-setup.sh и отдаёт ему (так же устроен pjsip_bans.conf).
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return text


async def apply_hints(engine: Any, ami: Ami) -> None:
    """Обновить файл и, если он изменился с прошлого раза, перечитать диалплан."""

    def work() -> str:
        with Session(engine) as db:
            return write(db)

    try:
        text = await asyncio.to_thread(work)
    except OSError:
        log.exception("Не удалось записать %s", hints_path())
        return
    if _applied.get(hints_path()) != text:
        await ami.command("dialplan reload")
        _applied[hints_path()] = text


def forget() -> None:
    """Asterisk мог перезапуститься: при следующем обходе перечитать диалплан заново."""
    _applied.clear()
