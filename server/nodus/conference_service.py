"""Конференции: модераторы, живой список участников, отключение, вызов группы, запись.

Состав комнаты берётся у Asterisk по AMI (ConfbridgeList), в базе его нет. Если связи с
Asterisk нет, список недоступен (ConfError 503), а звонки в комнату продолжают работать.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus import clock
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.models import (
    Cdr,
    ConferenceGroup,
    ConferenceGroupMember,
    ConferenceModerator,
    ConferenceRoom,
    Extension,
    PsContact,
)

log = logging.getLogger("nodus.conference")

DEFAULT_PROFILE = "default_user"
MODERATOR_PROFILE = "moderator_user"
_DURATION = re.compile(r"^(\d+):(\d{2}):(\d{2})$")
_EXT_CHANNEL = re.compile(r"^PJSIP/(\d+)-")


class ConfError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def ami_factory() -> Ami:
    return Ami(*settings_from_env())


def _seconds(text: str) -> int:
    m = _DURATION.match(text.strip())
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else 0


def is_moderator(db: Session, room_id: int, number: str) -> bool:
    return (
        db.scalar(
            select(ConferenceModerator.id)
            .join(Extension, Extension.id == ConferenceModerator.extension_id)
            .where(
                ConferenceModerator.room_id == room_id,
                Extension.number == number,
                Extension.is_deleted.is_(False),
            )
        )
        is not None
    )


def moderators(db: Session, room_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Extension.id, Extension.number, Extension.name)
        .join(ConferenceModerator, ConferenceModerator.extension_id == Extension.id)
        .where(ConferenceModerator.room_id == room_id, Extension.is_deleted.is_(False))
        .order_by(Extension.number)
    )
    return [{"id": i, "number": n, "name": nm} for i, n, nm in rows]


def set_moderators(db: Session, room_id: int, ext_ids: list[int]) -> None:
    ids = sorted(set(ext_ids))
    found = set(
        db.scalars(
            select(Extension.id).where(Extension.id.in_(ids), Extension.is_deleted.is_(False))
        )
    )
    if found != set(ids):
        raise ConfError("Модератор: добавочный не найден", 422)
    for m in db.scalars(select(ConferenceModerator).where(ConferenceModerator.room_id == room_id)):
        if m.extension_id not in found:
            db.delete(m)
    have = set(
        db.scalars(
            select(ConferenceModerator.extension_id).where(ConferenceModerator.room_id == room_id)
        )
    )
    db.add_all(ConferenceModerator(room_id=room_id, extension_id=i) for i in found - have)
    db.flush()


def apply_moderator(db: Session, plan: dict[str, Any], caller: str) -> None:
    """Модератору из списка комнаты: без PIN и с правами управления."""
    room = plan.get("room")
    if plan.get("action") != "conference" or not room:
        return
    if is_moderator(db, room["id"], caller):
        room["pin"] = ""
        room["modpin"] = ""
        room["profile"] = MODERATOR_PROFILE


# ---- живой состав --------------------------------------------------------------------------


def _number(m: dict[str, str]) -> str:
    """Номер участника. Для звонка, который создал портал, в CallerID стоит номер комнаты,
    поэтому у добавочных берём номер из имени канала."""
    found = _EXT_CHANNEL.match(m.get("Channel", ""))
    return found[1] if found else m.get("CallerIDNum", "")


async def _members(ami: Ami, number: str) -> list[dict[str, str]]:
    try:
        return await ami.action_list("ConfbridgeList", Conference=number)
    except AmiError as e:
        if "onference" in str(e):  # «No active conferences», «No Conference by that name»
            return []
        raise


async def _live(factory: Callable[[], Ami], number: str) -> list[dict[str, Any]]:
    ami = factory()
    await ami.connect()
    try:
        members = await _members(ami, number)
        if not members:
            return []
        seconds = {}
        for ch in await ami.action_list("CoreShowChannels"):
            seconds[ch.get("Channel", "")] = _seconds(ch.get("Duration", ""))
        now = clock.utcnow()
        out = []
        for m in members:
            secs = seconds.get(m.get("Channel", ""), 0)
            out.append({
                "channel": m.get("Channel", ""),
                "number": _number(m),
                "name": m.get("CallerIDName", "") if m.get("CallerIDName") != "<unknown>" else "",
                "moderator": m.get("Admin") == "Yes",
                "muted": m.get("Muted") == "Yes",
                "seconds": secs,
                "since": (now - timedelta(seconds=secs)).isoformat() if secs else None,
            })  # fmt: skip
        return sorted(out, key=lambda p: -p["seconds"])
    finally:
        await ami.close()


def _run(coro: Any) -> Any:
    try:
        return asyncio.run(coro)
    except AmiError as e:
        raise ConfError(str(e), 503) from e
    except (OSError, RuntimeError) as e:
        raise ConfError(f"Нет связи с Asterisk: {e}", 503) from e


def live(room: ConferenceRoom) -> list[dict[str, Any]]:
    return _run(_live(ami_factory, room.number))


def is_active(number: str) -> bool:
    """Идёт ли сейчас конференция. Если Asterisk недоступен, считаем, что нет."""
    try:
        return bool(_run(_live(ami_factory, number)))
    except ConfError:
        return False


async def _control(
    factory: Callable[[], Ami], number: str, action: str, channel: str | None
) -> int:
    ami = factory()
    await ami.connect()
    try:
        members = await _members(ami, number)
        targets = [m["Channel"] for m in members if channel in (None, m.get("Channel"))]
        if channel is not None and not targets:
            raise ConfError("Участника уже нет в комнате", 404)
        done = 0
        failure = ""
        # всем: сначала обычные участники, модераторы последними — уход «отмеченного» модератора
        # сам закрывает комнату, и остальные каналы к этому моменту уже исчезают
        order = sorted(
            targets,
            key=lambda c: next(
                (m.get("Admin") == "Yes" for m in members if m.get("Channel") == c), False
            ),
        )
        for ch in order:
            try:
                res = await ami.action(action, Conference=number, Channel=ch)
            except AmiError as e:
                res = {"Response": "Error", "Message": str(e)}
            if res.get("Response") == "Success":
                done += 1
            elif channel is not None:
                raise ConfError(res.get("Message", "Asterisk не выполнил команду"), 502)
            else:  # при закрытии комнаты часть каналов уже ушла сама — это не ошибка
                failure = res.get("Message", "Asterisk не выполнил команду")
        if channel is None and targets and not done:
            left = await _members(ami, number)
            if left:
                raise ConfError(failure or "Asterisk не выполнил команду", 502)
        return done if channel is None else len(targets)
    finally:
        await ami.close()


def control(room: ConferenceRoom, action: str, channel: str | None) -> int:
    """action: ConfbridgeKick, ConfbridgeMute, ConfbridgeUnmute; channel=None — всем."""
    return _run(_control(ami_factory, room.number, action, channel))


# ---- группы участников и вызов группы в комнату -----------------------------------------


def group_members(db: Session, group_id: int) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Extension.id, Extension.number, Extension.name)
        .join(ConferenceGroupMember, ConferenceGroupMember.extension_id == Extension.id)
        .where(ConferenceGroupMember.group_id == group_id, Extension.is_deleted.is_(False))
        .order_by(Extension.number)
    )
    return [{"id": i, "number": n, "name": nm} for i, n, nm in rows]


def set_group_members(db: Session, group_id: int, ext_ids: list[int]) -> None:
    ids = set(ext_ids)
    found = set(
        db.scalars(
            select(Extension.id).where(Extension.id.in_(ids), Extension.is_deleted.is_(False))
        )
    )
    if found != ids:
        raise ConfError("Участник: добавочный не найден", 422)
    have = {
        m.extension_id: m
        for m in db.scalars(
            select(ConferenceGroupMember).where(ConferenceGroupMember.group_id == group_id)
        )
    }
    for ext_id, m in have.items():
        if ext_id not in found:
            db.delete(m)
    db.add_all(ConferenceGroupMember(group_id=group_id, extension_id=i) for i in found - set(have))
    db.flush()


async def _invite(
    factory: Callable[[], Ami], room: dict[str, Any], calls: list[dict[str, Any]]
) -> int:
    ami = factory()
    await ami.connect()
    sent = 0
    try:
        for c in calls:
            variables = [
                f"NODUS_ROOM={room['number']}", f"NODUS_MAX={room['max']}",
                f"NODUS_PROFILE={c['profile']}", f"NODUS_CDR={c['cdr']}", f"NODUS_REC={c['rec']}",
            ]  # fmt: skip
            ok = await ami.originate_queued(
                Channel=f"PJSIP/{c['number']}", Context="nodus-run", Exten="confgo", Priority=1,
                CallerID=f'"Конференция {room["name"]}" <{room["number"]}>', Timeout=20000,
                Variable=variables,
            )  # fmt: skip
            sent += 1 if ok else 0
        return sent
    finally:
        await ami.close()


def _invite_members(
    db: Session, room: ConferenceRoom, members: list[dict[str, Any]]
) -> dict[str, int]:
    if not room.enabled:
        raise ConfError("Комната выключена", 409)
    inside = {p["number"] for p in live(room)}
    active = bool(inside)
    todo = [m for m in members if m["number"] not in inside]
    calls = []
    for m in todo:
        cdr = cdrs.start_call(
            db, uniqueid=None, direction="internal", caller=room.number, callee=m["number"]
        )
        rec = ""
        if room.record and not active:  # запись ведёт тот, кто вошёл первым
            rec = cdrs.recording_path(db, cdr)
            active = bool(rec)
        calls.append({
            "number": m["number"], "cdr": cdr.id, "rec": rec,
            "profile": MODERATOR_PROFILE if is_moderator(db, room.id, m["number"])
            else DEFAULT_PROFILE,
        })  # fmt: skip
    db.commit()
    info = {"number": room.number, "name": room.name, "max": room.max_participants}
    sent = _run(_invite(ami_factory, info, calls)) if calls else 0
    return {"called": sent, "already_in": len(members) - len(todo), "failed": len(todo) - sent}


def invite_group(db: Session, room: ConferenceRoom, group_id: int) -> dict[str, int]:
    """Звонит всем из группы и соединяет с комнатой. Тем, кто уже в ней, не звонит."""
    members = group_members(db, group_id)
    if not members:
        raise ConfError("В группе нет участников", 409)
    return _invite_members(db, room, members)


def invite_one(db: Session, room: ConferenceRoom, number: str) -> dict[str, int]:
    """Перезвонить одному добавочному (например, тому, кто не взял трубку)."""
    ext = db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )
    if ext is None:
        raise ConfError("Добавочный не найден", 404)
    return _invite_members(db, room, [{"id": ext.id, "number": ext.number, "name": ext.name}])


ABSENT_MINUTES = 30  # кого приглашали за это время и нет в комнате, показываем с «Перезвонить»


RING_SECONDS = 20  # сколько звонит приглашение (Timeout в Originate)


def absent(db: Session, room: ConferenceRoom, inside: set[str]) -> list[dict[str, str]]:
    """Приглашённые в комнату за последние минуты, которых сейчас в ней нет.

    Если телефон не ответил или не в сети, обработчик завершения не запускается и запись журнала
    осталась бы «идущей» до уборки зависших; поэтому закрываем её здесь, как только это ясно."""
    now = clock.utcnow()
    since = now - timedelta(minutes=ABSENT_MINUTES)
    rows = db.scalars(
        select(Cdr)
        .where(Cdr.caller == room.number, Cdr.direction == "internal", Cdr.started_at >= since)
        .order_by(Cdr.started_at)
    ).all()
    last = {c.callee: c for c in rows}  # последняя попытка по каждому номеру
    found = db.execute(
        select(Extension.number, Extension.name).where(Extension.number.in_(list(last)))
    ).all()
    names = {n: nm for n, nm in found}
    online = set(
        db.scalars(
            select(PsContact.endpoint).where(
                PsContact.endpoint.in_(list(last)),
                PsContact.expiration_time > int(now.timestamp()),
            )
        )
    )
    label = {"no_answer": "не ответил", "busy": "занято", "rejected": "отклонил",
             "failed": "не удалось дозвониться", "in_progress": "вызов идёт",
             "answered": "вышел из комнаты"}  # fmt: skip
    out = []
    for n, c in last.items():
        if n in inside:
            continue
        status = c.disposition
        if status == "in_progress" and c.ended_at is None:
            age = (now - c.started_at).total_seconds()
            if n not in online:
                status = "failed"  # телефон не зарегистрирован: звонить некуда
            elif age > RING_SECONDS + 3:
                status = "no_answer"
            if status != "in_progress":
                c.disposition, c.ended_at, c.billsec = status, now, 0
                c.duration_seconds = max(0, int(age))
        out.append({
            "number": n, "name": names.get(n, ""),
            "status": "не в сети" if status == "failed" and n not in online
            else label.get(status, status),
        })  # fmt: skip
    db.flush()
    return out


def group_names(db: Session) -> list[ConferenceGroup]:
    return list(db.scalars(select(ConferenceGroup).order_by(ConferenceGroup.name)))
