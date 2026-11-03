"""Номерной план: диапазоны, направления набора, проверка «можно ли звонить»."""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from nodus.models import (
    DialDirection,
    DialRule,
    Extension,
    ExtensionGroup,
    Group,
    NumberRange,
)


def in_any_range(db: Session, number: str, *, skip_range_id: int | None = None) -> bool:
    q = (
        select(func.count())
        .select_from(NumberRange)
        .where(
            func.char_length(NumberRange.range_start) == len(number),
            NumberRange.range_start <= number,
            NumberRange.range_end >= number,
        )
    )
    if skip_range_id is not None:
        q = q.where(NumberRange.id != skip_range_id)
    return bool(db.scalar(q))


def alive_numbers_in(db: Session, start: str, end: str) -> list[str]:
    return list(
        db.scalars(
            select(Extension.number)
            .where(
                Extension.is_deleted.is_(False),
                func.char_length(Extension.number) == len(start),
                Extension.number >= start,
                Extension.number <= end,
            )
            .order_by(Extension.number)
        )
    )


def ranges_overlap(db: Session, start: str, end: str, *, skip_id: int | None = None) -> bool:
    q = (
        select(func.count())
        .select_from(NumberRange)
        .where(
            func.char_length(NumberRange.range_start) == len(start),
            NumberRange.range_start <= end,
            NumberRange.range_end >= start,
        )
    )
    if skip_id is not None:
        q = q.where(NumberRange.id != skip_id)
    return bool(db.scalar(q))


def range_view(db: Session, r: NumberRange) -> dict[str, Any]:
    used = alive_numbers_in(db, r.range_start, r.range_end)
    size = int(r.range_end) - int(r.range_start) + 1
    nxt = int(r.range_start)
    for u in used:
        if int(u) == nxt:
            nxt += 1
    next_free = str(nxt).zfill(len(r.range_start)) if nxt <= int(r.range_end) else None
    return {
        "id": r.id,
        "range_start": r.range_start,
        "range_end": r.range_end,
        "purpose": r.purpose,
        "comment": r.comment,
        "size": size,
        "used": len(used),
        "free": size - len(used),
        "next_free": next_free,
    }


def classify(db: Session, dialled: str) -> DialDirection | None:
    """Направление набранного номера: внутренний (по диапазонам) или самый длинный префикс."""
    directions = list(db.scalars(select(DialDirection)))
    if in_any_range(db, dialled):
        for d in directions:
            if d.kind == "internal":
                return d
    best: tuple[int, DialDirection] | None = None
    for d in directions:
        if d.kind != "prefix":
            continue
        for pre in d.prefixes or []:
            if pre and dialled.startswith(pre) and (best is None or len(pre) > best[0]):
                best = (len(pre), d)
    return best[1] if best else None


def effective_profile_ids(db: Session, ext: Extension) -> list[int]:
    if ext.profile_id is not None:
        return [ext.profile_id]
    rows = db.scalars(
        select(Group.profile_id)
        .join(ExtensionGroup, ExtensionGroup.group_id == Group.id)
        .where(ExtensionGroup.extension_id == ext.id, Group.profile_id.is_not(None))
        .distinct()
    )
    return sorted(rows)


def check_call(db: Session, caller_number: str, dialled: str) -> dict[str, Any]:
    ext = db.scalar(
        select(Extension).where(Extension.number == caller_number, Extension.is_deleted.is_(False))
    )
    if ext is None:
        return {"allowed": False, "reason": "Звонящего номера нет в системе"}
    if ext.status != "active":
        return {"allowed": False, "reason": "Номер отключён"}
    direction = classify(db, dialled)
    profiles = effective_profile_ids(db, ext)
    out: dict[str, Any] = {
        "direction": direction.name if direction else None,
        "profile_ids": profiles,
    }

    exc = list(
        db.scalars(
            select(DialRule).where(
                DialRule.direction_id.is_(None),
                or_(DialRule.profile_id.is_(None), DialRule.profile_id.in_(profiles or [0])),
            )
        )
    )
    matching = [r for r in exc if dialled.startswith(r.pattern or "\0")]
    if matching:
        best = max(
            matching, key=lambda r: (len(r.pattern or ""), r.profile_id is not None, not r.allow)
        )
        scope = "для всех" if best.profile_id is None else "для профиля"
        verb = "всегда разрешено" if best.allow else "всегда запрещено"
        return {
            **out,
            "allowed": best.allow,
            "reason": f"Исключение {best.pattern}: {verb} ({scope})",
        }

    if direction is None:
        return {**out, "allowed": False, "reason": "Направление набора не определено"}
    if not profiles:
        ok = direction.kind == "internal"
        why = (
            "Профиль не назначен: разрешены только внутренние"
            if ok
            else ("Профиль не назначен: разрешены только внутренние звонки")
        )
        return {**out, "allowed": ok, "reason": why}
    cells = {
        r.profile_id: r.allow
        for r in db.scalars(
            select(DialRule).where(
                and_(DialRule.direction_id == direction.id, DialRule.profile_id.in_(profiles))
            )
        )
    }
    ok = all(cells.get(p) is True for p in profiles)
    return {
        **out,
        "allowed": ok,
        "reason": f"Направление «{direction.name}»: "
        + ("разрешено" if ok else "запрещено профилем"),
    }
