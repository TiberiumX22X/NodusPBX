"""Выбор маршрута: входящие по маске, исходящие по самому длинному префиксу."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import numbering_service as ns
from nodus.models import InboundRoute, OutboundRoute, Trunk

PATTERN_RE = re.compile(r"^[0-9X]{1,32}$")


def mask_matches(pattern: str, number: str) -> bool:
    """Маска из цифр и X (любая цифра); длина должна совпасть."""
    if len(pattern) != len(number):
        return False
    return all(p == "X" or p == n for p, n in zip(pattern, number, strict=True))


def match_inbound(db: Session, trunk_id: int | None, number: str) -> InboundRoute | None:
    routes = db.scalars(
        select(InboundRoute)
        .where(InboundRoute.enabled.is_(True))
        .order_by(InboundRoute.position, InboundRoute.id)
    )
    for r in routes:
        if r.trunk_id not in (None, trunk_id):
            continue
        if mask_matches(r.pattern, number):
            return r
    return None


def match_outbound(db: Session, dialled: str) -> OutboundRoute | None:
    best: OutboundRoute | None = None
    for r in db.scalars(select(OutboundRoute).where(OutboundRoute.enabled.is_(True))):
        if dialled.startswith(r.prefix) and (best is None or len(r.prefix) > len(best.prefix)):
            best = r
    return best


def number_for_trunk(route: OutboundRoute, dialled: str) -> str:
    return route.add_prefix + dialled[route.strip_digits :]


def _trunk_name(db: Session, tid: int | None) -> str | None:
    t = db.get(Trunk, tid) if tid else None
    return t.name if t and not t.is_deleted else None


def resolve_outbound(db: Session, caller: str, dialled: str) -> dict[str, Any]:
    access = ns.check_call(db, caller, dialled)
    out: dict[str, Any] = {"access": access, "route": None, "number": None, "trunk": None,
                           "backup_trunk": None, "usable": False}  # fmt: skip
    if ns.in_any_range(db, dialled):
        out["note"] = "Внутренний вызов, во внешний канал не идёт"
        return out
    route = match_outbound(db, dialled)
    if route is None:
        out["note"] = "Нет маршрута для этого префикса"
        return out
    trunk = db.get(Trunk, route.trunk_id)
    out.update(
        route={"id": route.id, "prefix": route.prefix},
        number=number_for_trunk(route, dialled),
        trunk=_trunk_name(db, route.trunk_id),
        backup_trunk=_trunk_name(db, route.backup_trunk_id),
    )
    out["usable"] = bool(access["allowed"] and trunk and trunk.enabled and not trunk.is_deleted)
    if not access["allowed"]:
        out["note"] = "Звонок запрещён правами набора"
    elif not trunk or not trunk.enabled or trunk.is_deleted:
        out["note"] = "Транк маршрута выключен"
    return out
