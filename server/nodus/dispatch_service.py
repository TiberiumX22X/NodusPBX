"""Панель диспетчера: табло добавочных, вызовы выбранного номера, справочник, перевод, перехват.

Диспетчер отвечает на звонок на своём телефоне, а в портале видит этот вызов и переводит
его на номер, найденный в справочнике. Перевод и перехват идут через AMI.
"""

from __future__ import annotations

import asyncio
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.models import (
    CallQueue,
    Cdr,
    ConferenceRoom,
    DirectoryEntry,
    Extension,
    IvrMenu,
    PsContact,
    RingGroup,
)

STALE_HOURS = 6
LIMIT = 30
NUMBER = re.compile(r"^\+?[0-9*#]{1,31}$")
STATE_TITLES = {"free": "Свободен", "ringing": "Звонит", "talking": "Разговаривает",
                "calling": "Вызывает", "offline": "Не в сети", "disabled": "Отключён"}  # fmt: skip


class DispatchError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def ami_factory() -> Ami:
    return Ami(*settings_from_env())


def _active(db: Session) -> list[Cdr]:
    now = clock.utcnow()
    return list(
        db.scalars(
            select(Cdr)
            .where(
                Cdr.ended_at.is_(None),
                Cdr.disposition == "in_progress",
                Cdr.started_at > now - timedelta(hours=STALE_HOURS),
            )
            .order_by(Cdr.started_at)
        )
    )


def _names(db: Session) -> dict[str, str]:
    return {
        e.number: e.name
        for e in db.scalars(select(Extension).where(Extension.is_deleted.is_(False)))
    }


def _label(number: str, names: dict[str, str]) -> str:
    return names.get(number, "")


def _seconds(c: Cdr) -> int:
    start = c.answered_at or c.started_at
    return max(0, int((clock.utcnow() - start).total_seconds()))


def board(db: Session) -> list[dict[str, Any]]:
    """Все добавочные с состоянием: свободен, звонит, разговаривает, вызывает, не в сети."""
    now = clock.utcnow()
    ts = int(now.timestamp())
    online = {
        c.endpoint
        for c in db.scalars(select(PsContact).where(PsContact.expiration_time > ts))
        if c.endpoint
    }
    names = _names(db)
    ringing: dict[str, Cdr] = {}
    talking: dict[str, Cdr] = {}
    calling: dict[str, Cdr] = {}
    for c in _active(db):
        if c.answered_at is None:
            ringing.setdefault(c.callee, c)
            if c.direction in ("internal", "outbound"):
                calling.setdefault(c.caller, c)
        else:
            for n in (c.caller, c.callee, c.answered_by):
                if n:
                    talking.setdefault(n, c)
    rows = []
    for e in db.scalars(
        select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
    ):
        call: Cdr | None = None
        if e.status != "active":
            state = "disabled"
        elif e.number not in online:
            state = "offline"
        elif e.number in talking:
            state, call = "talking", talking[e.number]
        elif e.number in ringing:
            state, call = "ringing", ringing[e.number]
        elif e.number in calling:
            state, call = "calling", calling[e.number]
        else:
            state = "free"
        peer, peer_name = "", ""
        if call is not None:
            peer = call.caller if call.callee == e.number else call.callee
            peer_name = names.get(peer) or (call.caller_name if peer == call.caller else "") or ""
        rows.append(
            {
                "number": e.number,
                "name": e.name,
                "state": state,
                "state_title": STATE_TITLES[state],
                "peer": peer,
                "peer_name": peer_name,
                "seconds": _seconds(call) if call is not None else 0,
            }
        )
    return rows


def my_calls(db: Session, ext: str) -> list[dict[str, Any]]:
    """Идущие и звонящие вызовы выбранного добавочного диспетчера."""
    names = _names(db)
    out = []
    for c in _active(db):
        if ext not in (c.caller, c.callee, c.answered_by):
            continue
        incoming = c.callee == ext or (c.answered_by == ext and c.caller != ext)
        peer = c.caller if incoming else c.callee
        out.append(
            {
                "id": c.id,
                "peer": peer,
                "peer_name": names.get(peer) or (c.caller_name if incoming else "") or "",
                "direction": c.direction,
                "incoming": incoming,
                "ringing": c.answered_at is None,
                "seconds": _seconds(c),
            }
        )
    return out


def _tokens(q: str) -> list[str]:
    return [t.lower() for t in q.split() if t.strip()]


def _hit(tokens: list[str], *fields: str | None) -> bool:
    hay = " ".join(f for f in fields if f).lower()
    return all(t in hay for t in tokens)


def directory_search(db: Session, q: str,
                     states: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Поиск по всем номерам станции: по номеру или по словам из названия (без регистра)."""
    tokens = _tokens(q)
    if not tokens:
        return []
    if states is None:
        states = {r["number"]: r for r in board(db)}
    out: list[dict[str, Any]] = []

    def add(kind: str, number: str, name: str, extra: str = "") -> None:
        row = {"kind": kind, "number": number, "name": name, "extra": extra, "state": "",
               "state_title": ""}  # fmt: skip
        if kind == "extension" and number in states:
            row["state"] = states[number]["state"]
            row["state_title"] = states[number]["state_title"]
        out.append(row)

    ext_by_id = {
        e.id: e for e in db.scalars(select(Extension).where(Extension.is_deleted.is_(False)))
    }
    for e in sorted(ext_by_id.values(), key=lambda x: x.number):
        if e.status == "active" and _hit(tokens, e.number, e.name):
            add("extension", e.number, e.name)
    for d in db.scalars(
        select(DirectoryEntry)
        .where(DirectoryEntry.is_deleted.is_(False))
        .order_by(DirectoryEntry.full_name)
    ):
        ext = ext_by_id.get(d.extension_id) if d.extension_id else None
        extra = ", ".join(x for x in (d.position, d.department) if x)
        if not _hit(tokens, d.full_name, d.position, d.department, d.mobile,
                    ext.number if ext else None):  # fmt: skip
            continue
        if ext is not None and ext.status == "active":
            if not any(r["kind"] == "extension" and r["number"] == ext.number and
                       r["name"] == d.full_name for r in out):  # fmt: skip
                add("person", ext.number, d.full_name, extra)
        if d.mobile and NUMBER.match(d.mobile.replace(" ", "").replace("-", "")):
            add("mobile", d.mobile.replace(" ", "").replace("-", ""), d.full_name,
                "мобильный" + (f", {extra}" if extra else ""))  # fmt: skip
    for model, kind in ((RingGroup, "ring_group"), (CallQueue, "queue"), (IvrMenu, "ivr"),
                        (ConferenceRoom, "conference")):  # fmt: skip
        for r in db.scalars(select(model).order_by(model.number)):
            if _hit(tokens, r.number, r.name):
                add(kind, r.number, r.name)
    return out[:LIMIT]


def _check_target(target: str) -> str:
    t = target.replace(" ", "")
    if not NUMBER.match(t):
        raise DispatchError("Номер: цифры, *, #, возможно + в начале", 422)
    return t


def _check_ext(db: Session, ext: str) -> None:
    if not db.scalar(
        select(Extension.id).where(
            Extension.number == ext, Extension.is_deleted.is_(False), Extension.status == "active"
        )
    ):
        raise DispatchError("Ваш добавочный не найден или отключён", 422)


async def _bridged_channel(ami: Ami, ext: str, selected: str = "") -> str | None:
    rows = await ami.action_list("CoreShowChannels")
    matches = []
    for r in rows:
        ch = r.get("Channel", "")
        if re.match(rf"^PJSIP/{re.escape(ext)}-[0-9a-fA-F]+$", ch) and r.get("BridgeId"):
            matches.append(ch)
    if selected:
        if selected not in matches:
            raise DispatchError("Выбранный разговор уже завершён или не принадлежит вашему номеру")
        return selected
    if len(matches) > 1:
        raise DispatchError("У номера несколько разговоров: выберите, какой перевести")
    return matches[0] if matches else None


async def _transfer(ext: str, target: str, selected: str = "") -> None:
    ami = ami_factory()
    await ami.connect()
    try:
        ch = await _bridged_channel(ami, ext, selected)
        if ch is None:
            raise DispatchError("У вашего номера нет разговора, который можно перевести")
        res = await ami.action("BlindTransfer", Channel=ch, Context="from-internal", Exten=target)
        if res.get("Response") == "Error":
            raise DispatchError(res.get("Message", "Asterisk не выполнил перевод"), 503)
    finally:
        await ami.close()


def transfer(db: Session, ext: str, target: str, selected: str = "") -> str:
    """Переводит текущий разговор добавочного ext на номер target (без предупреждения)."""
    target = _check_target(target)
    _check_ext(db, ext)
    if target == ext:
        raise DispatchError("Нельзя перевести вызов на свой же номер", 422)
    try:
        asyncio.run(_transfer(ext, target, selected))
    except AmiError as e:
        raise DispatchError(str(e), 503) from e
    return target


async def _pickup(ext: str, target: str) -> bool:
    ami = ami_factory()
    await ami.connect()
    try:
        return await ami.originate_queued(
            Channel=f"PJSIP/{ext}", Application="PickupChan",
            Data=f"PJSIP/{target}-,p", CallerID='"Перехват" <pickup>', Timeout=30000,
        )  # fmt: skip
    finally:
        await ami.close()


def pickup(db: Session, ext: str, target: str) -> None:
    """Перехватывает звонок, который сейчас звонит на добавочном target: зазвонит телефон ext."""
    _check_ext(db, ext)
    if target == ext:
        raise DispatchError("Нельзя перехватить звонок на свой номер", 422)
    from nodus import dispatch_live

    channels = dispatch_live.snapshot(ami_factory)
    if channels is None:
        raise DispatchError("Не удалось проверить звонок через Asterisk: повторите позже", 503)
    current = dispatch_live.state(db, "", channels)["board"]
    row = next((r for r in current if r["number"] == target), None)
    if row is None:
        raise DispatchError("Такого добавочного нет", 422)
    if row["state"] != "ringing":
        raise DispatchError("На этом номере сейчас ничего не звонит")
    ts = int(clock.utcnow().timestamp())
    if not db.scalar(
        select(PsContact.id)
        .where(PsContact.endpoint == ext, PsContact.expiration_time > ts)
        .limit(1)
    ):
        raise DispatchError("Ваш телефон не в сети: подключитесь и повторите")
    try:
        ok = asyncio.run(_pickup(ext, target))
    except AmiError as e:
        raise DispatchError(str(e), 503) from e
    if not ok:
        raise DispatchError("Asterisk не принял запрос", 503)
