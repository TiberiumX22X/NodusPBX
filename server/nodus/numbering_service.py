"""Номерной план: диапазоны, направления набора, проверка «можно ли звонить»."""

from __future__ import annotations

from typing import Any

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from nodus.models import (
    DialDirection,
    DialProfile,
    DialRule,
    Extension,
    ExtensionGroup,
    Group,
    NumberRange,
)


def write_lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(207006, 0)"))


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


def check_call(
    db: Session,
    caller_number: str,
    dialled: str,
    *,
    explain: bool = False,
) -> dict[str, Any]:
    trace: list[dict[str, str]] = []

    def result(allowed: bool, reason: str, **details: Any) -> dict[str, Any]:
        value = {**details, "allowed": allowed, "reason": reason}
        if explain:
            value["trace"] = [*trace, {"title": "Результат прав", "detail": reason}]
        return value

    ext = db.scalar(
        select(Extension).where(Extension.number == caller_number, Extension.is_deleted.is_(False))
    )
    if ext is None:
        return result(False, "Звонящего номера нет в системе")
    if ext.status != "active":
        return result(False, "Номер отключён")
    trace.append({"title": "Звонящий", "detail": f"{ext.number} · {ext.name}"})
    direction = classify(db, dialled)
    profiles = effective_profile_ids(db, ext)
    out: dict[str, Any] = {
        "direction": direction.name if direction else None,
        "profile_ids": profiles,
    }
    if explain:
        selected = list(db.scalars(select(DialProfile).where(DialProfile.id.in_(profiles))))
        out["profiles"] = [{"id": p.id, "name": p.name} for p in selected]
        source = (
            "личный профиль" if ext.profile_id else "профили групп" if profiles else "без профиля"
        )
        out["profile_source"] = source
        trace.append(
            {
                "title": "Источник прав",
                "detail": source
                + ": "
                + (", ".join(p.name for p in selected) or "только внутренние по умолчанию"),
            }
        )
        candidates = [
            {"name": d.name, "prefix": pre}
            for d in db.scalars(select(DialDirection))
            if d.kind == "prefix"
            for pre in d.prefixes or []
            if pre and dialled.startswith(pre)
        ]
        candidates.sort(key=lambda row: -len(row["prefix"]))
        out["candidates"] = candidates
        prefix = next(
            (c["prefix"] for c in candidates if direction and c["name"] == direction.name), None
        )
        detail = (
            "Внутренний диапазон имеет приоритет"
            if direction and direction.kind == "internal"
            else f"Самый длинный префикс: {prefix}"
            if prefix
            else "Совпадений не найдено"
        )
        trace.append(
            {
                "title": "Направление",
                "detail": f"{direction.name}: {detail}" if direction else detail,
            }
        )

    exc = list(
        db.scalars(
            select(DialRule).where(
                DialRule.direction_id.is_(None),
                or_(DialRule.profile_id.is_(None), DialRule.profile_id.in_(profiles or [0])),
            )
        )
    )
    matching = [
        r
        for r in exc
        if (
            dialled == r.pattern
            if r.match_type == "exact"
            else dialled.startswith(r.pattern or "\0")
        )
    ]
    if matching:
        best = max(
            matching,
            key=lambda r: (
                len(r.pattern or ""),
                r.match_type == "exact",
                r.profile_id is not None,
                not r.allow,
            ),
        )
        scope = "для всех" if best.profile_id is None else "для профиля"
        verb = "разрешено" if best.allow else "запрещено"
        if explain:
            trace.append(
                {
                    "title": "Исключение",
                    "detail": f"{best.pattern} · "
                    f"{'точный номер' if best.match_type == 'exact' else 'начинается с'} · {scope}",
                }
            )
        return result(best.allow, f"Исключение {best.pattern}: {verb} ({scope})", **out)

    trace.append({"title": "Исключения", "detail": "Подходящих исключений нет"})

    if direction is None:
        return result(False, "Направление набора не определено", **out)
    if not profiles:
        ok = direction.kind == "internal"
        why = (
            "Профиль не назначен: разрешены только внутренние"
            if ok
            else ("Профиль не назначен: разрешены только внутренние звонки")
        )
        return result(ok, why, **out)
    cells = {
        r.profile_id: r.allow
        for r in db.scalars(
            select(DialRule).where(
                and_(DialRule.direction_id == direction.id, DialRule.profile_id.in_(profiles))
            )
        )
    }
    ok = all(cells.get(p) is True for p in profiles)
    if explain:
        trace.extend(
            {
                "title": p.name,
                "detail": "Разрешает"
                if cells.get(p.id) is True
                else "Запрещает (включая незаданную клетку)",
            }
            for p in selected
        )
    return result(
        ok,
        f"Направление «{direction.name}»: " + ("разрешено" if ok else "запрещено профилем"),
        **out,
    )


def effective_max_duration(db: Session, caller: str | None = None) -> int:
    from nodus.settings_store import get_setting

    limits = [int(get_setting(db, "calls.max_duration_seconds"))]
    ext = (
        db.scalar(
            select(Extension).where(Extension.number == caller, Extension.is_deleted.is_(False))
        )
        if caller
        else None
    )
    if ext:
        limits.extend(
            v
            for v in db.scalars(
                select(DialProfile.max_call_seconds).where(
                    DialProfile.id.in_(effective_profile_ids(db, ext))
                )
            )
            if v is not None
        )
    return min((v for v in limits if v > 0), default=0)
