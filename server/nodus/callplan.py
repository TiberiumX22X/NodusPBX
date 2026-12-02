"""План вызова: что делать Asterisk с вызовом. Чистая логика на данных БД, без сети.

План — словарь: action (dial, conference, reject), steps (по очереди: список строк набора
через «&» и таймаут), reason, room, mark, attempt_id, group_id.
"""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import antifraud_service as af
from nodus import callflow_service as cf
from nodus import clock
from nodus import forward_service as fwd
from nodus import numbering_service as ns
from nodus import routing_service as rs
from nodus import voicemail_service as vm
from nodus.asterisk_sync import queue_name, trunk_endpoint
from nodus.models import (
    CallQueue,
    ConferenceRoom,
    Extension,
    ExtensionGroup,
    IvrMenu,
    IvrOption,
    RingGroup,
    RingGroupMember,
    Schedule,
)
from nodus.settings_store import get_setting

MAX_DEPTH = 5
MARK = "[Подозрительный] "


# отказы «такого номера нет» уходят причиной 1 (404), остальные — 21 (403)
UNALLOCATED = {"Номер не назначен", "Нет входящего маршрута", "Нет маршрута"}


def _reject(reason: str, **extra: Any) -> dict[str, Any]:
    return {"action": "reject", "steps": [], "reason": reason, **extra}


def _ext_by_number(db: Session, number: str) -> Extension | None:
    return db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )


def _active(db: Session, ext_id: int | None) -> Extension | None:
    e = db.get(Extension, ext_id) if ext_id else None
    return e if e and not e.is_deleted and e.status == "active" else None


def _ring_timeout(db: Session) -> int:
    return int(get_setting(db, "asterisk.ring_timeout"))


def _group_steps(db: Session, g: RingGroup, depth: int) -> list[dict[str, Any]]:
    members = [
        e
        for e in db.scalars(
            select(Extension)
            .join(RingGroupMember, RingGroupMember.extension_id == Extension.id)
            .where(RingGroupMember.ring_group_id == g.id, Extension.is_deleted.is_(False),
                   Extension.status == "active")
            .order_by(RingGroupMember.position)
        )
    ]  # fmt: skip
    if g.strategy == "memory" and g.last_extension_id:
        ids = [m.id for m in members]
        if g.last_extension_id in ids:
            i = ids.index(g.last_extension_id) + 1
            members = members[i:] + members[:i]
    steps: list[dict[str, Any]] = []
    if members:
        if g.strategy == "ringall":
            steps.append({"targets": [f"PJSIP/{m.number}" for m in members],
                          "timeout": g.timeout_seconds})  # fmt: skip
        else:
            steps += [
                {"targets": [f"PJSIP/{m.number}"], "timeout": g.timeout_seconds} for m in members
            ]
    if g.fallback_type != "none" and depth < MAX_DEPTH:
        steps += _dest_steps(db, g.fallback_type, g.fallback_id, depth + 1)
    return steps


def _queue_plan(db: Session, queue_id: int | None, depth: int) -> dict[str, Any]:
    q = db.get(CallQueue, queue_id) if queue_id else None
    if q is None:
        return _reject("Очередь не найдена")
    steps = _dest_steps(db, q.fallback_type, q.fallback_id, depth + 1) if depth < MAX_DEPTH else []
    return {"action": "queue", "steps": steps, "queue": {"name": queue_name(q.id),
            "max_wait": q.max_wait}}  # fmt: skip


def _sound_path(db: Session, sound_id: int | None) -> str:
    """Путь к голосовому файлу без расширения; пусто, если файла нет."""
    if not sound_id:
        return ""
    base = os.path.join(str(get_setting(db, "ivr.sounds_dir")), str(sound_id))
    return base if os.path.exists(base + ".wav") else ""


def _ivr_plan(db: Session, ivr_id: int | None, depth: int) -> dict[str, Any]:
    m = db.get(IvrMenu, ivr_id) if ivr_id else None
    if m is None:
        return _reject("Меню IVR не найдено")
    length = 6 if m.allow_extension_dial else 1
    return {"action": "ivr", "steps": [], "ivr": {"id": m.id, "sound": _sound_path(db, m.sound_id),
            "wait": m.wait_seconds, "len": length}}  # fmt: skip


def plan_ivr_choice(db: Session, ivr_id: int, digits: str, attempt: int) -> dict[str, Any]:
    """Ответ на нажатие в меню: куда идти, повторить вопрос или завершить."""
    m = db.get(IvrMenu, ivr_id)
    if m is None:
        return _reject("Меню IVR не найдено")
    digits = digits.strip()
    if digits:
        opt = db.scalar(
            select(IvrOption).where(IvrOption.ivr_id == m.id, IvrOption.digit == digits)
        )
        if opt is not None and opt.dest_type != "none":
            return _plan_dest(db, opt.dest_type, opt.dest_id, 1)
        if opt is not None:
            return _reject("IVR: отбой по выбору")
        if m.allow_extension_dial and (e := _ext_by_number(db, digits)) and e.status == "active":
            return _plan_dest(db, "extension", e.id, 1)
    if attempt >= m.retries:
        if m.fail_type == "none":
            return _reject("IVR: нет выбора")
        return _plan_dest(db, m.fail_type, m.fail_id, 1)
    return {"action": "ivr_retry", "steps": [], "attempt": attempt + 1}


def _trunk_steps(db: Session, owner: str, number: str) -> list[dict[str, Any]]:
    """Шаги набора внешнего номера по исходящему маршруту; права набора — как у `owner`."""
    from nodus.models import Trunk

    res = rs.resolve_outbound(db, owner, number)
    route = rs.match_outbound(db, number) if res["usable"] else None
    steps: list[dict[str, Any]] = []
    for tid in (route.trunk_id, route.backup_trunk_id) if route else ():
        t = db.get(Trunk, tid) if tid is not None else None
        if t is None or t.is_deleted or not t.enabled:
            continue
        steps.append({"targets": [f"PJSIP/{res['number']}@{trunk_endpoint(tid)}"],
                      "timeout": 60})  # fmt: skip
    return steps


def _forward_steps(db: Session, e: Extension, rule: Any, depth: int, seen: set[int]):
    """Шаги набора назначения переадресации; пусто, если назначение недоступно или петля."""
    if depth >= MAX_DEPTH:
        return []
    if rule.dest_type == "extension":
        target = _active(db, rule.dest_id)
        if target is None or target.id in seen:
            return []
        return _ext_steps(db, target, depth + 1, seen | {target.id}, False)
    if rule.dest_type == "ring_group":
        g = db.get(RingGroup, rule.dest_id) if rule.dest_id else None
        return _group_steps(db, g, depth + 1) if g else []
    if rule.dest_type == "external" and rule.dest_number:
        return _trunk_steps(db, e.number, rule.dest_number)
    return []


def _ext_steps(db: Session, e: Extension, depth: int, seen: set[int], conditional: bool):
    """Шаги набора добавочного с учётом его переадресации.

    «Всегда» заменяет звонок на свой телефон; «занято», «не отвечает», «недоступен» идут после
    него и срабатывают только по соответствующему итогу (`when`). Условные правила цепочки
    переадресаций не разворачиваются: у назначения учитывается только «всегда».
    """
    own = {"targets": [f"PJSIP/{e.number}"], "timeout": _ring_timeout(db)}
    rules = fwd.active_rules(db, e.id)
    if "always" in rules:
        steps = _forward_steps(db, e, rules["always"], depth, seen)
        if steps:
            return steps
    if "no_answer" in rules and rules["no_answer"].timeout_seconds:
        own["timeout"] = rules["no_answer"].timeout_seconds
    steps = [own]
    if conditional:
        for cond in fwd.ORDER:
            if cond not in rules:
                continue
            extra = _forward_steps(db, e, rules[cond], depth, seen)
            for i, st in enumerate(extra):
                steps.append({**st, "when": fwd.WHEN[cond] if i == 0 else "+"})
    return steps


def _dest_steps(
    db: Session, dest_type: str, dest_id: int | None, depth: int = 0
) -> list[dict[str, Any]]:
    if dest_type == "extension":
        e = _active(db, dest_id)
        return _ext_steps(db, e, depth, {e.id}, True) if e else []
    if dest_type == "ring_group":
        g = db.get(RingGroup, dest_id) if dest_id else None
        return _group_steps(db, g, depth) if g else []
    return []


def _plan_dest(db: Session, dest_type: str, dest_id: int | None, depth: int = 0) -> dict[str, Any]:
    """Назначение (добавочный, группа вызова, расписание, комната, организационная группа)."""
    if depth > MAX_DEPTH:
        return _reject("Слишком длинная цепочка назначений")
    if dest_type == "conference":
        room = db.get(ConferenceRoom, dest_id) if dest_id else None
        if room is None or not room.enabled:
            return _reject("Конференц-комната недоступна")
        return {"action": "conference", "steps": [], "room": {"id": room.id, "name": room.name,
                "number": room.number, "pin": room.pin or "", "modpin": room.moderator_pin or "",
                "max": room.max_participants, "record": room.record,
                "profile": "default_user"}}  # fmt: skip
    if dest_type == "queue":
        return _queue_plan(db, dest_id, depth)
    if dest_type == "ivr":
        return _ivr_plan(db, dest_id, depth)
    if dest_type == "schedule":
        sch = db.get(Schedule, dest_id) if dest_id else None
        if sch is None:
            return _reject("Расписание не найдено")
        st = cf.schedule_state(db, sch, clock.utcnow())
        if st["dest_type"] == "none":
            return _reject(f"{st['reason']}: отбой")
        return _plan_dest(db, st["dest_type"], st["dest_id"], depth + 1)
    if dest_type == "group":  # организационная группа: звонок всем участникам сразу
        ids = db.scalars(
            select(ExtensionGroup.extension_id).where(ExtensionGroup.group_id == dest_id)
        )
        nums = [e.number for i in ids if (e := _active(db, i))]
        if not nums:
            return _reject("В группе нет доступных добавочных")
        return {"action": "dial", "steps": [{"targets": [f"PJSIP/{n}" for n in nums],
                "timeout": _ring_timeout(db)}]}  # fmt: skip
    steps = _dest_steps(db, dest_type, dest_id, depth)
    if not steps:
        return _reject("Назначение недоступно")
    plan = {"action": "dial", "steps": steps}
    if dest_type == "ring_group":
        plan["group_id"] = dest_id
    if dest_type == "extension":
        e = _active(db, dest_id)
        # безусловная переадресация уводит звонок с телефона: ящик тогда не нужен
        if e and steps[0]["targets"] == [f"PJSIP/{e.number}"]:
            vm.attach(db, plan, e)
    return plan


def plan_internal(db: Session, caller: str, dialled: str) -> dict[str, Any]:
    """Вызов от добавочного: свой номер, группа, комната или внешний маршрут."""
    plan = _plan_internal(db, caller, dialled)
    external = not ns.in_any_range(db, dialled)
    plan["direction"] = "outbound" if external else "internal"
    return plan


def _plan_internal(db: Session, caller: str, dialled: str) -> dict[str, Any]:
    access = ns.check_call(db, caller, dialled)
    if not access["allowed"]:
        return _reject(access["reason"])
    ext = _ext_by_number(db, dialled)
    if ext is not None:
        return (
            _plan_dest(db, "extension", ext.id)
            if ext.status == "active"
            else _reject("Номер отключён")
        )
    rg = db.scalar(select(RingGroup).where(RingGroup.number == dialled))
    if rg is not None:
        return _plan_dest(db, "ring_group", rg.id)
    room = db.scalar(select(ConferenceRoom).where(ConferenceRoom.number == dialled))
    if room is not None:
        return _plan_dest(db, "conference", room.id)
    queue = db.scalar(select(CallQueue).where(CallQueue.number == dialled))
    if queue is not None:
        return _plan_dest(db, "queue", queue.id)
    ivr = db.scalar(select(IvrMenu).where(IvrMenu.number == dialled))
    if ivr is not None:
        return _plan_dest(db, "ivr", ivr.id)
    if ns.in_any_range(db, dialled):
        return _reject("Номер не назначен")
    res = rs.resolve_outbound(db, caller, dialled)
    if not res["usable"]:
        return _reject(res.get("note") or "Нет маршрута")
    route = rs.match_outbound(db, dialled)
    steps = _trunk_steps(db, caller, dialled)
    if not steps:
        return _reject("Транки маршрута выключены")
    verdict = af.on_outbound(db, caller, dialled)
    if verdict["action"] == "rejected":
        return _reject("Антифрод: превышен лимит исходящих за рубеж и на платные номера")
    return {"action": "dial", "steps": steps, "number": res["number"], "trunk_id": route.trunk_id,
            "mark": verdict["action"] == "marked"}  # fmt: skip


def plan_incoming(db: Session, trunk_id: int | None, caller: str, callee: str) -> dict[str, Any]:
    """Входящий с транка: антифрод, затем входящий маршрут по маске."""
    verdict = af.on_incoming(db, caller, callee, external_line=True)
    base = {"attempt_id": verdict["attempt_id"], "mark": verdict["action"] == "marked"}
    if verdict["action"] == "rejected":
        return _reject("Антифрод: вызов отклонён", direction="inbound", **base)
    route = rs.match_inbound(db, trunk_id, callee)
    if route is None:
        return _reject("Нет входящего маршрута", direction="inbound", **base)
    if route.dest_type == "extension":
        plan = _plan_dest(db, "extension", route.extension_id)
    elif route.dest_type == "group":
        plan = _plan_dest(db, "group", route.group_id)
    else:
        plan = _plan_dest(db, route.dest_type, route.dest_id)
    return {**plan, **base, "direction": "inbound"}


def mark_answered(db: Session, group_id: int, endpoint: str) -> None:
    """Запоминает, кто ответил в группе (порядок «memory»)."""
    g = db.get(RingGroup, group_id)
    ext = _ext_by_number(db, endpoint)
    if g is not None and ext is not None:
        g.last_extension_id = ext.id
