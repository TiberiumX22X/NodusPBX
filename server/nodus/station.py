"""Паспорт станции: чья это копия и куда её можно накатить.

Копия содержит всю базу, в том числе то, что принадлежит конкретной станции и узлу: идентификатор
установки, список узлов (имена, адреса, роли), сетевые настройки и порты SIP. Если вернуть их
из копии, снятой на другой станции или при другом составе пары, второй узел «получит» чужие
настройки. Поэтому копия несёт паспорт, перед восстановлением паспорт сверяется с текущей
станцией, а узловые данные по умолчанию остаются теми, что были до восстановления.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from nodus import ha
from nodus.apply_service import KEYS as NETWORK_KEYS
from nodus.models import InstallInfo, Node, Setting


def ha_status() -> dict[str, Any] | None:
    return ha.read_status()


def describe(db: Session) -> dict[str, Any]:
    """Паспорт текущей станции (попадает в manifest копии)."""
    info = db.scalar(select(InstallInfo))
    nodes = [{"name": n.name, "address": n.address}
             for n in db.scalars(select(Node).order_by(Node.name))]  # fmt: skip
    net = {k: v for k, v in db.execute(select(Setting.key, Setting.value)
                                       .where(Setting.key.in_(NETWORK_KEYS)))}  # fmt: skip
    ha = ha_status()
    return {
        "installation_id": info.installation_id if info else None,
        "nodes": nodes,
        "network": net,
        "ha": ha is not None,
        "source_node": ha.get("node") if ha else None,
        "source_role": ha.get("local") if ha else None,
    }


def compare(copy: dict[str, Any] | None, here: dict[str, Any]) -> dict[str, Any]:
    """Сверка паспорта копии с текущей станцией: блокировки, предупреждения, различия."""
    blockers: list[str] = []
    warnings: list[str] = []
    if here.get("ha") and here.get("source_role") == "standby":
        blockers.append(
            "Это резервный узел: восстанавливайте на главном (по адресу VIP), "
            "база дойдёт до резервного по репликации."
        )
    if copy is None:
        warnings.append(
            "В копии нет паспорта станции (сделана прежней версией): "
            "определить, с какой станции и узла она снята, нельзя."
        )
        return {
            "known": False,
            "same_station": None,
            "same_nodes": None,
            "same_network": None,
            "blockers": blockers,
            "warnings": warnings,
            "copy": None,
        }
    same_station = copy.get("installation_id") == here.get("installation_id")
    names = lambda d: sorted((n["name"], n["address"]) for n in d.get("nodes", []))  # noqa: E731
    same_nodes = names(copy) == names(here)
    same_net = (copy.get("network") or {}) == (here.get("network") or {})
    if not same_station:
        warnings.append("Копия снята на ДРУГОЙ станции (другой идентификатор установки).")
    if not same_nodes:
        warnings.append("Состав узлов в копии отличается от текущего (имена или адреса).")
    if not same_net:
        warnings.append("Сетевые настройки и порты SIP в копии отличаются от текущих.")
    if copy.get("ha") and not here.get("ha"):
        warnings.append("Копия снята на паре с резервированием, а здесь оно не настроено.")
    if here.get("ha") and copy.get("source_role") == "standby":
        warnings.append("Копия снята на резервном узле.")
    return {"known": True, "same_station": same_station, "same_nodes": same_nodes,
            "same_network": same_net, "blockers": blockers, "warnings": warnings,
            "copy": {"source_node": copy.get("source_node"), "source_role": copy.get("source_role"),
                     "nodes": copy.get("nodes", [])}}  # fmt: skip


def save(db: Session, path: Path) -> None:
    """До восстановления: запомнить узловые данные этой станции."""
    path.write_text(json.dumps(describe(db) | {"roles": {
        n.name: n.role for n in db.scalars(select(Node))}}, ensure_ascii=False))  # fmt: skip
    path.chmod(0o600)


def load(db: Session, path: Path) -> None:
    """После восстановления: вернуть узлы, сеть и идентификатор этой станции."""
    d = json.loads(path.read_text(encoding="utf-8"))
    roles = d.get("roles", {})
    db.execute(delete(Node))
    for n in d.get("nodes", []):
        db.add(Node(name=n["name"], address=n["address"], role=roles.get(n["name"], "unknown")))
    info = db.scalar(select(InstallInfo))
    if d.get("installation_id"):
        if info is None:
            db.execute(text("INSERT INTO install_info (id, installation_id) VALUES (1, :i)"),
                       {"i": d["installation_id"]})  # fmt: skip
        else:
            info.installation_id = d["installation_id"]
    for k, v in (d.get("network") or {}).items():
        row = db.scalar(select(Setting).where(Setting.key == k))
        if row is not None:
            row.value = v
    db.commit()
