"""Прошивки телефонов: сводка по моделям, раздача вкл/выкл, лишние файлы.

Загрузка файла прошивки модели и сама раздача (`/prov/firmware/...`) уже есть в phones.py;
здесь один экран «что загружено, кому нужно обновление».
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Device, PhoneModel, Setting
from nodus.provisioning import FIRMWARE_FILE_RE
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/firmware", tags=["firmware"])
edit = require_permission("devices.edit")
_hashes: dict[tuple[str, int, int], str] = {}


def _folder(ctx: Ctx) -> Path:
    return Path(str(get_setting(ctx.db, "provisioning.firmware_dir")))


def sha256(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _hashes:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _hashes.clear() if len(_hashes) > 200 else None
        _hashes[key] = h.hexdigest()
    return _hashes[key]


def _file_info(folder: Path, name: str | None) -> dict[str, Any] | None:
    if not name:
        return None
    p = folder / name
    try:
        st = p.stat()
    except OSError:
        return {"name": name, "missing": True}
    return {
        "name": name,
        "missing": False,
        "bytes": st.st_size,
        "uploaded_at": datetime.fromtimestamp(st.st_mtime, UTC).isoformat(),
        "sha256": sha256(p),
    }


@router.get("")
def overview(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    folder = _folder(ctx)
    devices: dict[int, list[Device]] = {}
    for d in ctx.db.scalars(select(Device).where(Device.is_deleted.is_(False))):
        devices.setdefault(d.model_id, []).append(d)
    used: set[str] = set()
    models = []
    for m in ctx.db.scalars(select(PhoneModel).order_by(PhoneModel.name)):
        ds = devices.get(m.id, [])
        if m.firmware_file:
            used.add(m.firmware_file)
        target = (m.firmware or "").strip()
        outdated = [d for d in ds if target and d.firmware and d.firmware != target]
        models.append(
            {
                "id": m.id,
                "name": m.name,
                "vendor": m.vendor,
                "target": target or None,
                "file": _file_info(folder, m.firmware_file),
                "devices": len(ds),
                "unknown": sum(1 for d in ds if not d.firmware),
                "outdated": len(outdated),
                "outdated_ids": [d.id for d in outdated],
                "versions": sorted({d.firmware for d in ds if d.firmware}),
            }
        )
    orphans = []
    try:
        for p in sorted(folder.iterdir()):
            if p.is_file() and not p.name.startswith(".") and p.name not in used:
                orphans.append({"name": p.name, "bytes": p.stat().st_size})
    except OSError:
        pass
    return {
        "enabled": bool(get_setting(ctx.db, "provisioning.firmware_enabled")),
        "folder": str(folder),
        "models": models,
        "orphans": orphans,
    }


class EnabledIn(BaseModel):
    enabled: bool


@router.put("/enabled")
def set_enabled(body: EnabledIn, ctx: Ctx = Depends(edit)) -> dict[str, bool]:
    row = ctx.db.scalar(select(Setting).where(Setting.key == "provisioning.firmware_enabled"))
    if row is None:
        raise HTTPException(404, "Нет настройки раздачи прошивок")
    if row.value != body.enabled:
        row.value = body.enabled
        row.updated_by = ctx.user.id
        write_audit(ctx.db, "setting_changed", user_id=ctx.user.id, object_type="setting",
                    object_id=row.key, details={"key": row.key, "value": body.enabled},
                    ip=ctx.ip)  # fmt: skip
        ctx.db.commit()
    return {"enabled": body.enabled}


@router.delete("/files/{name}")
def delete_orphan(name: str, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    """Удалить файл, который не назначен ни одной модели."""
    if not FIRMWARE_FILE_RE.match(name):
        raise HTTPException(422, "Неверное имя файла")
    in_use = ctx.db.scalar(select(PhoneModel.id).where(PhoneModel.firmware_file == name).limit(1))
    if in_use:
        raise HTTPException(409, "Файл назначен модели: уберите его в карточке модели")
    path = _folder(ctx) / name
    if not path.is_file():
        raise HTTPException(404, "Файла нет")
    path.unlink()
    write_audit(ctx.db, "firmware_deleted", user_id=ctx.user.id, object_type="firmware",
                object_id=None, details={"file": name, "orphan": True}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "deleted"}
