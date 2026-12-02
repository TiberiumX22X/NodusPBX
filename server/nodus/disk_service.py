"""Контроль места на дисках узла и автоочистка записей при заполнении раздела.

Проверяются разделы: записи (recordings.dir), резервные копии (backup.dir), база (disk.db_path)
и, если включён, внешний архив-папка. Предупреждение и ошибка — события центра событий; когда
места снова достаточно, событие закрывается. Автоочистка удаляет самые старые записи этого узла
(сначала уже отправленные во внешний архив), пока раздел не опустится до целевого заполнения.
"""

from __future__ import annotations

import os
import shutil
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock, events_service
from nodus.audit import write_audit
from nodus.cdr_service import node_name
from nodus.models import Recording
from nodus.settings_store import get_setting


def usage(path: str) -> tuple[int, int] | None:
    """(всего, занято) в байтах для раздела, на котором лежит путь; None — раздела нет."""
    p = Path(path)
    while not p.exists():
        if p == p.parent:
            return None
        p = p.parent
    try:
        total, used, _free = shutil.disk_usage(p)
    except OSError:
        return None
    return total, used


def _device(path: str) -> int | None:
    p = Path(path)
    while not p.exists():
        if p == p.parent:
            return None
        p = p.parent
    try:
        return os.stat(p).st_dev
    except OSError:
        return None


def _targets(db: Session) -> list[tuple[str, str, str]]:
    """(код, название, путь) проверяемых разделов."""
    out = [
        ("recordings", "Записи разговоров", str(get_setting(db, "recordings.dir"))),
        ("backups", "Резервные копии", str(get_setting(db, "backup.dir"))),
    ]
    dbp = str(get_setting(db, "disk.db_path") or "")
    if dbp:
        out.append(("database", "База данных", dbp))
    if get_setting(db, "archive.enabled") and get_setting(db, "archive.mode") == "path":
        ap = str(get_setting(db, "archive.path") or "")
        if ap:
            out.append(("archive", "Внешний архив (папка)", ap))
    return out


def level_for(percent: float, warn: int, critical: int) -> str | None:
    if percent >= critical:
        return "error"
    if percent >= warn:
        return "warning"
    return None


def status(db: Session) -> list[dict[str, Any]]:
    """Состояние разделов для экрана и проверки."""
    warn = int(get_setting(db, "disk.warn_percent"))
    crit = int(get_setting(db, "disk.critical_percent"))
    rows: list[dict[str, Any]] = []
    for code, name, path in _targets(db):
        u = usage(path)
        row: dict[str, Any] = {"code": code, "name": name, "path": path, "device": _device(path)}
        if u is None:
            row.update(available=False, total=0, used=0, free=0, percent=0.0, level=None)
        else:
            total, used = u
            percent = round(used * 100 / total, 1) if total else 0.0
            row.update(available=True, total=total, used=used, free=total - used,
                       percent=percent, level=level_for(percent, warn, crit))  # fmt: skip
        rows.append(row)
    return rows


def check(db: Session) -> list[dict[str, Any]]:
    """Проверка: события при заполнении, закрытие, когда места достаточно. Коммит — вызывающий."""
    node = node_name()
    rows = status(db)
    for r in rows:
        key = f"{node}:{r['code']}"
        if not r["available"]:
            events_service.emit(
                db, "disk", "disk_unavailable",
                f"Нет доступа к разделу «{r['name']}» ({r['path']})",
                level="warning", dedupe_key=key, node=node, details={"path": r["path"]},
                recovery_managed=True,
            )  # fmt: skip
            continue
        events_service.resolve(db, "disk_unavailable", key)
        if r["level"]:
            events_service.emit(
                db, "disk", "disk_full",
                f"Раздел «{r['name']}» занят на {r['percent']:g} % "
                f"(свободно {r['free'] // 2**20} МБ)",
                level=r["level"], dedupe_key=key, node=node,
                details={"path": r["path"], "percent": r["percent"], "free_bytes": r["free"]},
                recovery_managed=True,
            )  # fmt: skip
        else:
            events_service.resolve(db, "disk_full", key)
    return rows


def autoclean(db: Session, *, force: bool = False, user_id: int | None = None) -> dict[str, Any]:
    """Удаляет самые старые записи этого узла, пока раздел записей занят больше целевого процента.

    Начинает, когда занято не меньше disk.autoclean_percent (или всегда при force).
    Записи моложе disk.min_keep_days не трогает. Коммит делает вызывающий."""
    enabled = bool(get_setting(db, "disk.autoclean_enabled"))
    start = int(get_setting(db, "disk.autoclean_percent"))
    target = int(get_setting(db, "disk.autoclean_target_percent"))
    keep = int(get_setting(db, "disk.min_keep_days"))
    rec_dir = str(get_setting(db, "recordings.dir"))
    node = node_name()
    key = f"{node}:recordings"
    result: dict[str, Any] = {"ran": False, "deleted": 0, "bytes": 0, "unarchived": 0}
    if not enabled and not force:
        return result
    u = usage(rec_dir)
    if u is None:
        return result
    total, used = u
    percent = used * 100 / total if total else 0.0
    if not force and percent < start:
        events_service.resolve(db, "autoclean_stuck", key)
        return result
    result.update(ran=True, percent_before=round(percent, 1))
    cutoff = clock.utcnow() - timedelta(days=keep)
    q = (
        select(Recording)
        .where(
            Recording.deleted_at.is_(None),
            Recording.node == node,
            Recording.created_at < cutoff,
        )
        .order_by(
            (Recording.archive_status == "archived").desc(),
            Recording.created_at,
            Recording.id,
        )
    )
    oldest = None
    for rec in db.scalars(q):
        if used * 100 / total <= target:
            break
        try:
            size = os.path.getsize(rec.path)
        except OSError:
            size = 0
        try:
            os.remove(rec.path)
        except FileNotFoundError:
            pass
        except OSError:
            continue
        rec.deleted_at = clock.utcnow()
        result["deleted"] += 1
        result["bytes"] += size
        if rec.archive_status != "archived":
            result["unarchived"] += 1
        oldest = oldest or rec.created_at
        used = max(0, used - size)
        u2 = usage(rec_dir)  # реальное значение: файлы могли быть и вне учёта
        if u2:
            total, used = u2
    after = used * 100 / total if total else 0.0
    result["percent_after"] = round(after, 1)
    if result["deleted"]:
        write_audit(
            db, "recordings_autoclean", user_id=user_id, object_type="recordings",
            details={"node": node, "deleted": result["deleted"], "bytes": result["bytes"],
                     "unarchived": result["unarchived"], "percent_before": result["percent_before"],
                     "percent_after": result["percent_after"],
                     "oldest": oldest.isoformat() if oldest else None},
        )  # fmt: skip
        events_service.emit(
            db, "disk", "recordings_autoclean",
            f"Автоочистка: удалено записей {result['deleted']} ({result['bytes'] // 2**20} МБ), "
            f"раздел записей теперь занят на {result['percent_after']:g} %"
            + (f"; не успели уйти во внешний архив: {result['unarchived']}"
               if result["unarchived"] else ""),
            level="warning", node=node, dedupe_key=key, details=dict(result),
        )  # fmt: skip
    if after > target and not force:
        events_service.emit(
            db, "disk", "autoclean_stuck",
            f"Раздел записей занят на {after:.0f} %, а автоочистка больше ничего не может удалить "
            f"(остались записи моложе {keep} сут. или чужие). Освободите место вручную.",
            level="error", node=node, dedupe_key=key,
            recovery_managed=True,
        )  # fmt: skip
    else:
        events_service.resolve(db, "autoclean_stuck", key)
    return result
