"""Политика записи: что записывать из внутренних и внешних звонков.

Режимы (настройки recordings.internal_mode и recordings.external_mode):
all — все звонки, none — не записывать, selected — только если звонок касается списка,
except — все, кроме звонков, которых касается список. Список — добавочные и линии
(таблица recording_targets). Внутренний звонок «касается» списка, если в нём участвует
добавочный из списка. Внешний — если он идёт через линию из списка или в нём участвует
добавочный из списка. Общий выключатель recordings.enabled сильнее режимов.
Конференции пока не записываются (запись конференции — в срезе «Конференции»).
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus.models import Extension, RecordingTarget
from nodus.settings_store import get_setting

MODES = ("all", "none", "selected", "except")
# свой добавочный; номер у линии («PJSIP/…@транк») участником не считается
_TARGET = re.compile(r"^PJSIP/(\d+)$")


def parties(plan: dict[str, Any], caller: str, callee: str) -> set[str]:
    """Номера добавочных, которые участвуют в звонке (по плану набора)."""
    nums = {caller, callee}
    for step in plan.get("steps", []):
        for t in step.get("targets", []):
            m = _TARGET.match(t)
            if m:
                nums.add(m.group(1))
    return {n for n in nums if n.isdigit()}


def targets(db: Session) -> tuple[set[int], set[int]]:
    """(id добавочных из списка, id линий из списка)."""
    ext: set[int] = set()
    trunk: set[int] = set()
    for t in db.scalars(select(RecordingTarget)):
        if t.extension_id is not None:
            ext.add(t.extension_id)
        elif t.trunk_id is not None:
            trunk.add(t.trunk_id)
    return ext, trunk


def should_record(db: Session, plan: dict[str, Any], caller: str, callee: str) -> bool:
    """Нужно ли записывать этот звонок (общий выключатель проверяет вызывающий)."""
    internal = plan.get("direction", "internal") == "internal"
    key = "recordings.internal_mode" if internal else "recordings.external_mode"
    mode = str(get_setting(db, key))
    if mode == "all":
        return True
    if mode == "none":
        return False
    ext_ids, trunk_ids = targets(db)
    nums = parties(plan, caller, callee)
    hit = False
    if nums and ext_ids:
        found = set(
            db.scalars(
                select(Extension.id).where(
                    Extension.number.in_(nums), Extension.is_deleted.is_(False)
                )
            )
        )
        hit = bool(found & ext_ids)
    if not internal and plan.get("trunk_id") in trunk_ids:
        hit = True
    return hit if mode == "selected" else not hit
