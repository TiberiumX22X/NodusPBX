"""Группы вызова, расписания, комнаты: общие проверки номеров, назначений и рабочих часов."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from nodus import numbering_service as ns
from nodus.models import (
    CallQueue,
    ConferenceRoom,
    Extension,
    InboundRoute,
    IvrMenu,
    IvrOption,
    RingGroup,
    Schedule,
    ScheduleHoliday,
)
from nodus.stationtime import station_tz

DEST_TYPES = ("extension", "ring_group", "conference", "queue", "ivr", "none")
DEST_MODELS: dict[str, Any] = {
    "extension": Extension, "ring_group": RingGroup, "conference": ConferenceRoom,
    "queue": CallQueue, "ivr": IvrMenu,
}  # fmt: skip


def number_owner(db: Session, number: str, skip: tuple[str, int] | None = None) -> str | None:
    """Кто уже занимает номер: добавочный, группа вызова или комната."""
    ext = db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )
    if ext and skip != ("extension", ext.id):
        return f"добавочный {ext.name}"
    rg = db.scalar(select(RingGroup).where(RingGroup.number == number))
    if rg and skip != ("ring_group", rg.id):
        return f"группа вызова «{rg.name}»"
    room = db.scalar(select(ConferenceRoom).where(ConferenceRoom.number == number))
    if room and skip != ("conference", room.id):
        return f"комната «{room.name}»"
    q = db.scalar(select(CallQueue).where(CallQueue.number == number))
    if q and skip != ("queue", q.id):
        return f"очередь «{q.name}»"
    ivr = db.scalar(select(IvrMenu).where(IvrMenu.number == number))
    if ivr and skip != ("ivr", ivr.id):
        return f"меню IVR «{ivr.name}»"
    return None


def check_new_number(db: Session, number: str, skip: tuple[str, int] | None = None) -> None:
    if not ns.in_any_range(db, number):
        raise HTTPException(422, "Номер вне заданных диапазонов")
    owner = number_owner(db, number, skip)
    if owner:
        raise HTTPException(409, f"Номер уже занят: {owner}")


def validate_dest(db: Session, dest_type: str, dest_id: int | None) -> None:
    if dest_type not in DEST_TYPES:
        raise HTTPException(422, "Неизвестный тип назначения")
    if dest_type == "none":
        return
    model = DEST_MODELS[dest_type]
    row = db.get(model, dest_id) if dest_id else None
    if row is None or getattr(row, "is_deleted", False):
        raise HTTPException(422, "Назначение не найдено")


def dest_label(db: Session, dest_type: str, dest_id: int | None) -> str:
    if dest_type == "none" or not dest_id:
        return "Отбой"
    if dest_type == "extension":
        e = db.get(Extension, dest_id)
        return f"{e.number} {e.name}" if e else "—"
    if dest_type == "ring_group":
        g = db.get(RingGroup, dest_id)
        return f"{g.number} {g.name}" if g else "—"
    if dest_type in ("conference", "queue", "ivr"):
        c = db.get(DEST_MODELS[dest_type], dest_id)
        return f"{c.number} {c.name}" if c else "—"
    return "—"


def usages(db: Session, kind: str, obj_id: int) -> list[str]:
    """Где объект используется как назначение; нужно, чтобы не удалить занятое."""
    out: list[str] = []
    if kind in ("ring_group", "schedule", "conference", "queue", "ivr"):
        n = len(
            db.scalars(
                select(InboundRoute.id).where(
                    InboundRoute.dest_type == kind, InboundRoute.dest_id == obj_id
                )
            ).all()
        )
        if n:
            out.append(f"входящие маршруты ({n})")
    if kind in ("ring_group", "conference", "queue", "ivr"):
        for s in db.scalars(
            select(Schedule).where(
                or_(
                    (Schedule.main_type == kind) & (Schedule.main_id == obj_id),
                    (Schedule.alt_type == kind) & (Schedule.alt_id == obj_id),
                )
            )
        ):
            out.append(f"расписание «{s.name}»")
    if kind == "ring_group":
        for g in db.scalars(
            select(RingGroup).where(
                RingGroup.fallback_type == kind, RingGroup.fallback_id == obj_id
            )
        ):
            out.append(f"группа вызова «{g.name}»")
    if kind in ("extension", "ring_group", "queue"):
        for q in db.scalars(
            select(CallQueue).where(
                CallQueue.fallback_type == kind, CallQueue.fallback_id == obj_id
            )
        ):
            out.append(f"очередь «{q.name}» (если никто не ответил)")
    if kind in ("extension", "ring_group", "queue", "ivr", "conference"):
        for m in db.scalars(
            select(IvrMenu)
            .join(IvrOption, IvrOption.ivr_id == IvrMenu.id)
            .where(IvrOption.dest_type == kind, IvrOption.dest_id == obj_id)
        ).unique():
            out.append(f"меню IVR «{m.name}»")
    if kind in ("extension", "ring_group", "queue"):
        for m in db.scalars(
            select(IvrMenu).where(IvrMenu.fail_type == kind, IvrMenu.fail_id == obj_id)
        ):
            out.append(f"меню IVR «{m.name}» (при ошибке)")
    return out


# ---- расписания ----------------------------------------------------------------------------


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def validate_hours(hours: dict[str, Any]) -> dict[str, list[list[str]]]:
    """Дни недели 1–7 (понедельник — 1); у дня список интервалов ["09:00", "18:00"]."""
    out: dict[str, list[list[str]]] = {}
    for day, spans in hours.items():
        if day not in {"1", "2", "3", "4", "5", "6", "7"} or not isinstance(spans, list):
            raise HTTPException(422, "Часы: дни недели от 1 до 7")
        parsed = []
        for span in spans:
            try:
                a, b = span
                for v in (a, b):
                    h, m = v.split(":")
                    if not (len(v) == 5 and 0 <= int(h) <= 23 and 0 <= int(m) <= 59):
                        raise ValueError
                if _minutes(a) >= _minutes(b):
                    raise ValueError
            except (ValueError, TypeError, AttributeError) as e:
                raise HTTPException(422, "Интервал: ЧЧ:ММ, начало раньше конца") from e
            parsed.append([a, b])
        parsed.sort(key=lambda s: _minutes(s[0]))
        for prev, cur in zip(parsed, parsed[1:], strict=False):
            if _minutes(cur[0]) < _minutes(prev[1]):
                raise HTTPException(422, "Интервалы одного дня пересекаются")
        out[day] = parsed
    return out


def schedule_state(db: Session, sch: Schedule, at: datetime) -> dict[str, Any]:
    """Открыто ли сейчас и куда идёт вызов. Время считается в поясе расписания."""
    tz = ZoneInfo(sch.timezone) if sch.timezone else station_tz(db)
    local = at.astimezone(tz)
    holiday = db.scalar(
        select(ScheduleHoliday).where(
            ScheduleHoliday.schedule_id == sch.id, ScheduleHoliday.day == local.date()
        )
    )
    open_now = False
    reason = "Вне рабочих часов"
    if holiday:
        reason = f"Праздник: {holiday.name}"
    else:
        minute = local.hour * 60 + local.minute
        for a, b in (sch.hours or {}).get(str(local.isoweekday()), []):
            if _minutes(a) <= minute < _minutes(b):
                open_now, reason = True, "Рабочее время"
                break
    t, i = (sch.main_type, sch.main_id) if open_now else (sch.alt_type, sch.alt_id)
    return {
        "open": open_now,
        "reason": reason,
        "local_time": local.strftime("%d.%m.%Y %H:%M"),
        "dest_type": t,
        "dest_id": i,
        "destination": dest_label(db, t, i),
    }
