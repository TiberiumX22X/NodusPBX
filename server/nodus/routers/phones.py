"""Модели телефонов, устройства по MAC и выдача настроек самим аппаратам."""

from __future__ import annotations

import csv
import io
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ValidationError, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from nodus import clock, csvsafe
from nodus import phone_catalog as catalog
from nodus import provisioning as pv
from nodus import reboot_service as rs
from nodus.audit import write_audit
from nodus.deps import Ctx, client_ip, get_db, require_permission
from nodus.models import (
    Device,
    DeviceKey,
    Extension,
    KeyTemplate,
    KeyTemplateItem,
    PhoneModel,
    PhoneProfile,
    Setting,
)
from nodus.phone_profiles import validate_overrides
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api", tags=["phones"])
prov_router = APIRouter(prefix="/prov", tags=["provisioning"])
edit = require_permission("devices.edit")

KEY_NUMBER = re.compile(r"^[0-9*#]{1,32}$")
KEY_MODES = ("blf", "line")
FIRMWARE_MAX_BYTES = 128 * 1024 * 1024


# ---- модели --------------------------------------------------------------------------------


class ModelIn(BaseModel):
    name: str
    vendor: str | None = None
    description: str | None = None
    firmware: str | None = None
    file_name_pattern: str = "{mac}.cfg"
    content_type: str = "text/plain; charset=utf-8"
    template_body: str = ""
    key_count: int = 0
    key_layout: dict[str, int] = {}
    params: dict[str, Any] = {}

    @field_validator("key_layout")
    @classmethod
    def _layout(cls, v: dict[str, int]) -> dict[str, int]:
        bounds = {
            "phone_page_size": (0, 200),
            "module_page_size": (1, 60),
            "module_pages": (1, 3),
            "max_modules": (0, 4),
        }
        if any(k not in bounds or not bounds[k][0] <= n <= bounds[k][1] for k, n in v.items()):
            raise ValueError("Некорректная раскладка клавиш")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v

    @field_validator("file_name_pattern")
    @classmethod
    def _pattern(cls, v: str) -> str:
        return pv.validate_file_pattern(v.strip())

    @field_validator("content_type")
    @classmethod
    def _ct(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^[a-z]+/[a-z0-9.+-]+(; ?charset=[A-Za-z0-9-]+)?$", v):
            raise ValueError("Тип содержимого, например text/plain; charset=utf-8")
        return v

    @field_validator("key_count")
    @classmethod
    def _keys(cls, v: int) -> int:
        if not 0 <= v <= 200:
            raise ValueError("Кнопок: от 0 до 200")
        return v


def _model_view(db: Session, m: PhoneModel) -> dict[str, Any]:
    count = db.scalar(
        select(func.count())
        .select_from(Device)
        .where(Device.model_id == m.id, Device.is_deleted.is_(False))
    )
    return {
        "id": m.id,
        "name": m.name,
        "vendor": m.vendor,
        "description": m.description,
        "firmware": m.firmware,
        "file_name_pattern": m.file_name_pattern,
        "content_type": m.content_type,
        "template_body": m.template_body,
        "key_count": m.key_count,
        "key_layout": catalog.key_layout(m),
        "params": pv.public_params(m.params),
        "firmware_file": m.firmware_file,
        "devices": count,
    }


def _model_data(body: ModelIn, current: PhoneModel | None) -> dict[str, Any]:
    data = body.model_dump()
    try:
        data["params"] = pv.validate_params(body.params, current.params if current else None)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return data


@router.get("/phone-timezones")
def timezones(ctx: Ctx = Depends(edit)) -> list[dict[str, str]]:
    return [{"value": "auto", "label": "Определяет сам аппарат (по DHCP)"}] + [
        {"value": z, "label": label} for z, label, _ in pv.TIMEZONES
    ]


def _check_template(body: ModelIn) -> None:
    try:
        pv.render(
            body.template_body,
            body.content_type,
            pv.sample_context(body.key_count, body.key_layout),
        )
    except pv.ConfigError as e:
        raise HTTPException(422, str(e)) from e


@router.get("/phone-catalog")
def phone_catalog(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    """Справочник моделей: линии, клавиши, модули расширения (см. nodus/phone_catalog.py)."""
    return catalog.CATALOG


@router.get("/phone-models")
def list_models(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(
        select(PhoneModel).where(PhoneModel.is_deleted.is_(False)).order_by(PhoneModel.name)
    )
    return [_model_view(ctx.db, m) for m in rows]


@router.get("/phone-models/examples")
def model_examples(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return pv.EXAMPLES


@router.post("/phone-models/preview")
def preview_model(body: ModelIn, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    """Пробная сборка по условным данным: шаблон проверяется до сохранения."""
    try:
        text = pv.render(
            body.template_body,
            body.content_type,
            pv.sample_context(body.key_count, body.key_layout),
        )
    except pv.ConfigError as e:
        raise HTTPException(422, str(e)) from e
    return {
        "file_name": pv.file_name(
            PhoneModel(file_name_pattern=body.file_name_pattern), "001565aa0001"
        ),
        "text": text,
    }


@router.post("/phone-models", status_code=201)
def create_model(body: ModelIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _check_template(body)
    m = PhoneModel(**_model_data(body, None), updated_by=ctx.user.id)
    ctx.db.add(m)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Модель с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "phone_model_created",
        user_id=ctx.user.id,
        object_type="phone_model",
        object_id=m.id,
        details={"name": m.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _model_view(ctx.db, m)


def _model_or_404(ctx: Ctx, mid: int) -> PhoneModel:
    m = ctx.db.get(PhoneModel, mid)
    if m is None or m.is_deleted:
        raise HTTPException(404, "Модель не найдена")
    return m


@router.put("/phone-models/{mid}")
def update_model(mid: int, body: ModelIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    m = _model_or_404(ctx, mid)
    _check_template(body)
    for k, v in _model_data(body, m).items():
        setattr(m, k, v)
    m.updated_by = ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Модель с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "phone_model_changed",
        user_id=ctx.user.id,
        object_type="phone_model",
        object_id=m.id,
        details={"name": m.name},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return _model_view(ctx.db, m)


@router.delete("/phone-models/{mid}")
def delete_model(mid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    m = _model_or_404(ctx, mid)
    if _model_view(ctx.db, m)["devices"]:
        raise HTTPException(409, "Есть устройства этой модели: сначала удалите или переведите их")
    write_audit(
        ctx.db,
        "phone_model_deleted",
        user_id=ctx.user.id,
        object_type="phone_model",
        object_id=m.id,
        details={"name": m.name},
        ip=ctx.ip,
    )
    m.is_deleted = True
    m.deleted_at = clock.utcnow()
    m.updated_by = ctx.user.id
    ctx.db.commit()
    return {"status": "deleted"}


# ---- устройства ----------------------------------------------------------------------------


class KeyIn(BaseModel):
    position: int
    number: str
    label: str | None = None
    mode: str = "blf"

    @field_validator("mode")
    @classmethod
    def _m(cls, v: str) -> str:
        if v not in KEY_MODES:
            raise ValueError("Тип кнопки: blf или line")
        return v

    @field_validator("number")
    @classmethod
    def _n(cls, v: str) -> str:
        v = v.strip()
        if not KEY_NUMBER.match(v):
            raise ValueError("Номер кнопки: цифры, * и #")
        return v

    @field_validator("label")
    @classmethod
    def _l(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise ValueError("В подписи кнопки нельзя переводы строк и управляющие символы")
        if len(v) > 128:
            raise ValueError("Подпись кнопки не длиннее 128 символов")
        return v.strip() or None


class DeviceIn(BaseModel):
    mac: str
    expected_mac: str | None = None
    model_id: int
    extension_id: int | None = None
    extension2_id: int | None = None
    key_template_id: int | None = None
    note: str | None = None
    modules: int = 0
    keys: list[KeyIn] = []
    profile_id: int | None = None
    params: dict[str, Any] = {}

    @field_validator("params")
    @classmethod
    def _params(cls, v: dict[str, Any]) -> dict[str, Any]:
        return validate_overrides(v)

    @field_validator("modules")
    @classmethod
    def _modules(cls, v: int) -> int:
        if not 0 <= v <= catalog.MAX_MODULES:
            raise ValueError(f"Модулей расширения от 0 до {catalog.MAX_MODULES}")
        return v

    @field_validator("mac", "expected_mac")
    @classmethod
    def _mac(cls, v: str | None) -> str | None:
        return pv.normalize_mac(v) if v is not None else None


def device_views(db: Session, devices: list[Device]) -> list[dict[str, Any]]:
    model_rows = {m.id: m for m in db.scalars(select(PhoneModel))}
    models = {mid: m.name for mid, m in model_rows.items()}
    exts = {e.id: e for e in db.scalars(select(Extension).where(Extension.is_deleted.is_(False)))}
    keys: dict[int, list[dict[str, Any]]] = {}
    for k in db.scalars(
        select(DeviceKey)
        .where(DeviceKey.device_id.in_([d.id for d in devices]))
        .order_by(DeviceKey.position)
    ):
        keys.setdefault(k.device_id, []).append(
            {"position": k.position, "number": k.number, "label": k.label, "mode": k.mode}
        )
    templates = {t.id: t.name for t in db.scalars(select(KeyTemplate))}
    profiles = {p.id: p.name for p in db.scalars(select(PhoneProfile))}
    out = []
    for d in devices:
        ext = exts.get(d.extension_id) if d.extension_id else None
        ext2 = exts.get(d.extension2_id) if d.extension2_id else None
        out.append(
            {
                "id": d.id,
                "mac": pv.display_mac(d.mac),
                "model_id": d.model_id,
                "model": models.get(d.model_id),
                "extension_id": ext.id if ext else None,
                "number": ext.number if ext else None,
                "name": ext.name if ext else None,
                "extension2_id": ext2.id if ext2 else None,
                "number2": ext2.number if ext2 else None,
                "key_template_id": d.key_template_id,
                "key_template": templates.get(d.key_template_id) if d.key_template_id else None,
                "profile_id": d.profile_id,
                "profile": profiles.get(d.profile_id),
                "params": d.params or {},
                "state": "assigned" if ext else "pending",
                "note": d.note,
                "modules": d.modules,
                "key_layout": catalog.key_layout(model_rows.get(d.model_id)),
                "last_fetch_at": d.last_fetch_at.isoformat() if d.last_fetch_at else None,
                "last_ip": d.last_ip,
                "firmware": d.firmware,
                "keys": keys.get(d.id, []),
            }
        )
    return out


def check_device(ctx: Ctx, body: DeviceIn, current: Device | None) -> PhoneModel:
    db = ctx.db
    if body.profile_id and db.get(PhoneProfile, body.profile_id) is None:
        raise HTTPException(422, "Нет такого профиля телефона")
    model = db.get(PhoneModel, body.model_id)
    if model is None or model.is_deleted:
        raise HTTPException(422, "Нет такой модели телефона")
    if body.extension2_id is not None and body.extension_id is None:
        raise HTTPException(422, "Вторая линия возможна только при заданной первой")
    ids = sorted({eid for eid in (body.extension_id, body.extension2_id) if eid})
    if ids:
        db.scalars(
            select(Extension).where(Extension.id.in_(ids)).order_by(Extension.id).with_for_update()
        ).all()
    for ext_id in (body.extension_id, body.extension2_id):
        if ext_id is None:
            continue
        ext = db.get(Extension, ext_id)
        if ext is None or ext.is_deleted:
            raise HTTPException(422, "Нет такого добавочного")
        q = (
            select(func.count())
            .select_from(Device)
            .where(
                (Device.extension_id == ext.id) | (Device.extension2_id == ext.id),
                Device.is_deleted.is_(False),
            )
        )
        if current is not None:
            q = q.where(Device.id != current.id)
        if db.scalar(q) >= ext.max_registrations:
            raise HTTPException(
                409, f"У номера {ext.number} уже {ext.max_registrations} устройств (предел)"
            )
    if body.key_template_id is not None and db.get(KeyTemplate, body.key_template_id) is None:
        raise HTTPException(422, "Нет такого шаблона кнопок")
    positions = [k.position for k in body.keys]
    if len(set(positions)) != len(positions):
        raise HTTPException(422, "Кнопки повторяются")
    if body.modules > catalog.key_layout(model)["max_modules"]:
        raise HTTPException(422, "Превышено число панелей для модели")
    limit = catalog.key_limit(model, body.modules)
    if any(not 1 <= p <= limit for p in positions):
        raise HTTPException(422, f"У телефона с модулями кнопок: {limit}")
    return model


def set_device_keys(ctx: Ctx, d: Device, keys: list[KeyIn]) -> None:
    ctx.db.execute(delete(DeviceKey).where(DeviceKey.device_id == d.id))
    for k in keys:
        ctx.db.add(
            DeviceKey(
                device_id=d.id, position=k.position, number=k.number, label=k.label, mode=k.mode
            )
        )


def device_or_404(ctx: Ctx, did: int) -> Device:
    d = ctx.db.get(Device, did)
    if d is None or d.is_deleted:
        raise HTTPException(404, "Устройство не найдено")
    return d


@router.get("/devices")
def list_devices(
    q: str | None = Query(None),
    model_id: int | None = Query(None),
    state: str | None = Query(None),
    ctx: Ctx = Depends(edit),
) -> list[dict[str, Any]]:
    stmt = select(Device).where(Device.is_deleted.is_(False)).order_by(Device.mac)
    if model_id:
        stmt = stmt.where(Device.model_id == model_id)
    if state == "pending":
        stmt = stmt.where(Device.extension_id.is_(None))
    elif state == "assigned":
        stmt = stmt.where(Device.extension_id.is_not(None))
    rows = device_views(ctx.db, list(ctx.db.scalars(stmt)))
    if q:
        needle = q.strip().lower().replace(":", "")
        rows = [
            r
            for r in rows
            if needle in r["mac"].lower().replace(":", "")
            or needle in (r["number"] or "")
            or needle in (r["name"] or "").lower()
        ]
    return rows


def save_device(ctx: Ctx, body: DeviceIn, current: Device | None = None) -> Device:
    """Одна проверка и запись для редактора, мастера, замены и пакетного назначения. Без commit."""
    old_mac = current.mac if current else None
    if current and body.expected_mac is not None and body.expected_mac != old_mac:
        raise HTTPException(409, "MAC уже изменён: обновите список и откройте устройство заново")
    if current and body.mac != old_mac and body.expected_mac is None:
        raise HTTPException(
            422, "Для исправления MAC откройте устройство заново и укажите прежний MAC"
        )
    check_device(ctx, body, current)
    d = current or Device(mac=body.mac)
    if current and body.mac != old_mac:
        d.mac = body.mac
        d.last_ip = d.last_fetch_at = d.firmware = None
    for field in (
        "model_id",
        "extension_id",
        "extension2_id",
        "key_template_id",
        "note",
        "modules",
    ):
        setattr(d, field, getattr(body, field))
    for field in ("profile_id", "params"):
        if current is None or field in body.model_fields_set:
            setattr(d, field, getattr(body, field))
    d.updated_by = ctx.user.id
    ctx.db.add(d)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        raise HTTPException(409, "Устройство с таким MAC уже есть") from e
    set_device_keys(ctx, d, body.keys)
    write_audit(
        ctx.db,
        "device_changed" if current else "device_created",
        user_id=ctx.user.id,
        object_type="device",
        object_id=d.id,
        details={
            "mac": d.mac,
            "extension_id": d.extension_id,
            **({"old_mac": old_mac} if current and old_mac != d.mac else {}),
        },
        ip=ctx.ip,
    )
    return d


@router.post("/devices", status_code=201)
def create_device(body: DeviceIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    d = save_device(ctx, body)
    ctx.db.commit()
    return device_views(ctx.db, [d])[0]


@router.put("/devices/{did}")
def update_device(did: int, body: DeviceIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    d = save_device(ctx, body, device_or_404(ctx, did))
    ctx.db.commit()
    return device_views(ctx.db, [d])[0]


class KeysIn(BaseModel):
    modules: int = 0
    keys: list[KeyIn] = []

    @field_validator("modules")
    @classmethod
    def _modules(cls, v: int) -> int:
        if not 0 <= v <= catalog.MAX_MODULES:
            raise ValueError(f"Модулей расширения от 0 до {catalog.MAX_MODULES}")
        return v


class KeysCsvIn(BaseModel):
    csv: str


KEY_FILE_LIMIT = 400  # строк в файле клавиш: 40 на аппарате и 4 модуля по 40 с запасом
_MODE_WORDS = {"blf": "blf", "line": "line", "линия": "line"}


@router.put("/devices/{did}/keys")
def put_device_keys(did: int, body: KeysIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Сохранить только клавиши и число модулей: остальное устройство не трогаем."""
    d = device_or_404(ctx, did)
    model = ctx.db.get(PhoneModel, d.model_id)
    positions = [k.position for k in body.keys]
    if len(set(positions)) != len(positions):
        raise HTTPException(422, "Клавиши повторяются")
    if body.modules > catalog.key_layout(model)["max_modules"]:
        raise HTTPException(422, "Превышено число панелей для модели")
    limit = catalog.key_limit(model, body.modules)
    if any(not 1 <= p <= limit for p in positions):
        raise HTTPException(422, f"У телефона с модулями клавиш: {limit}")
    d.modules, d.updated_by = body.modules, ctx.user.id
    set_device_keys(ctx, d, body.keys)
    write_audit(
        ctx.db,
        "device_keys_changed",
        user_id=ctx.user.id,
        object_type="device",
        object_id=d.id,
        details={"mac": d.mac, "keys": len(body.keys), "modules": body.modules},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return device_views(ctx.db, [d])[0]


@router.get("/devices/{did}/keys.csv")
def export_device_keys(did: int, ctx: Ctx = Depends(edit)) -> Response:
    d = device_or_404(ctx, did)
    model = ctx.db.get(PhoneModel, d.model_id)
    base = model.key_count if model else 0
    fname = d.mac.replace(":", "").lower()
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    w.writerow(["position", "zone", "mode", "number", "label"])
    for k in ctx.db.scalars(
        select(DeviceKey).where(DeviceKey.device_id == d.id).order_by(DeviceKey.position)
    ):
        w.writerow(
            [
                k.position,
                catalog.zone_name(k.position, base, model),
                k.mode,
                k.number,
                k.label or "",
            ]
        )
    write_audit(
        ctx.db,
        "device_keys_exported",
        user_id=ctx.user.id,
        object_type="device",
        object_id=d.id,
        ip=ctx.ip,
    )
    ctx.db.commit()
    return Response(
        "\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="keys-{fname}.csv"'},
    )


@router.post("/devices/{did}/keys/parse")
def parse_device_keys(did: int, body: KeysCsvIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Разобрать файл клавиш и показать результат, ничего не записывая: записывает редактор."""
    d = device_or_404(ctx, did)
    model = ctx.db.get(PhoneModel, d.model_id)
    base = model.key_count if model else 0
    if len(body.csv) > 200_000:
        raise HTTPException(413, "Файл слишком большой для списка клавиш")
    text = body.csv.lstrip("\ufeff")
    sample = text[:2000]
    delim = max(";,\t", key=sample.count)
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if len(rows) > KEY_FILE_LIMIT:
        raise HTTPException(422, f"В файле больше {KEY_FILE_LIMIT} строк")
    cols = ["position", "zone", "mode", "number", "label"]
    start = 0
    if rows and rows[0] and rows[0][0].strip().lower() in ("position", "клавиша", "позиция"):
        cols = [
            {"position": "position", "клавиша": "position", "позиция": "position",
             "zone": "zone", "зона": "zone", "mode": "mode", "тип": "mode",
             "number": "number", "номер": "number", "label": "label", "подпись": "label"}.get(
                c.strip().lower(), ""
            )
            for c in rows[0]
        ]  # fmt: skip
        start = 1
    if "position" not in cols or "number" not in cols:
        raise HTTPException(422, "Нужны колонки position и number")
    limit = catalog.key_limit(model, catalog.key_layout(model)["max_modules"])
    keys: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    seen: set[int] = set()
    for line_no, r in enumerate(rows[start:], start=start + 1):
        rec = {c: r[i].strip() for i, c in enumerate(cols) if c and i < len(r)}
        label = rec.get("label", "")
        if label.startswith("'") and label[1:2] in ("=", "+", "-", "@"):
            label = label[1:]  # апостроф поставила выгрузка, чтобы Excel не считал формулой
        try:
            pos = int(rec.get("position", ""))
            item = KeyIn(
                position=pos,
                number=rec.get("number", ""),
                label=label[:128] or None,
                mode=_MODE_WORDS.get(rec.get("mode", "blf").lower() or "blf", "?"),
            )
        except ValidationError as exc:
            msg = str(exc.errors()[0].get("msg", "")).replace("Value error, ", "")
            errors.append({"line": line_no, "error": msg or "Некорректная строка"})
            continue
        except ValueError:
            errors.append({"line": line_no, "error": "Номер клавиши должен быть числом"})
            continue
        if not 1 <= item.position <= limit:
            msg = f"Клавиша {item.position}: допустимо 1–{limit}"
            errors.append({"line": line_no, "error": msg})
        elif item.position in seen:
            errors.append({"line": line_no, "error": f"Клавиша {item.position} повторяется"})
        else:
            seen.add(item.position)
            keys.append(item.model_dump())
    keys.sort(key=lambda k: k["position"])
    top = max((k["position"] for k in keys), default=0)
    need = 0 if top <= base else -(-(top - base) // catalog.module_capacity(model))
    return {"keys": keys, "errors": errors, "modules_needed": need}


@router.delete("/devices/{did}")
def delete_device(did: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    d = device_or_404(ctx, did)
    d.is_deleted = True
    d.deleted_at = clock.utcnow()
    d.updated_by = ctx.user.id
    ctx.db.execute(delete(DeviceKey).where(DeviceKey.device_id == d.id))
    write_audit(
        ctx.db,
        "device_deleted",
        user_id=ctx.user.id,
        object_type="device",
        object_id=d.id,
        details={"mac": d.mac},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"status": "deleted"}


@router.get("/devices/{did}/config")
def device_config(did: int, request: Request, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    """Что получит телефон. Содержит пароль SIP, поэтому просмотр пишется в журнал."""
    d = device_or_404(ctx, did)
    model = ctx.db.get(PhoneModel, d.model_id)
    try:
        text = pv.render_device(ctx.db, d, model, request.headers.get("host"))
    except pv.ConfigError as e:
        raise HTTPException(409, str(e)) from e
    write_audit(
        ctx.db,
        "device_config_viewed",
        user_id=ctx.user.id,
        object_type="device",
        object_id=d.id,
        details={"mac": d.mac},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {
        "file_name": pv.file_name(model, d.mac),
        "content_type": model.content_type,
        "text": text,
    }


# ---- выдача настроек самим телефонам (без входа в портал) ----------------------------------------


def _gate(request: Request, db: Session) -> str | None:
    if not get_setting(db, "provisioning.enabled"):
        raise HTTPException(404)
    ip = client_ip(request)
    if not pv.network_allowed(db, ip):
        raise HTTPException(403, "Сеть не разрешена")
    return ip


@prov_router.get("/directory.xml")
def prov_directory_xml(request: Request, db: Session = Depends(get_db)) -> Response:
    _gate(request, db)
    return Response(pv.directory_xml(db), media_type="text/xml; charset=utf-8")


@prov_router.get("/phonebook.xml")
def prov_phonebook_xml(request: Request, db: Session = Depends(get_db)) -> Response:
    _gate(request, db)
    return Response(pv.phonebook_gs_xml(db), media_type="text/xml; charset=utf-8")


@prov_router.get("/firmware/{name}")
def prov_firmware(name: str, request: Request, db: Session = Depends(get_db)) -> Response:
    _gate(request, db)
    if not get_setting(db, "provisioning.firmware_enabled"):
        raise HTTPException(404)
    if not pv.FIRMWARE_FILE_RE.match(name) or not db.scalar(
        select(func.count()).select_from(PhoneModel).where(PhoneModel.firmware_file == name)
    ):
        raise HTTPException(404)
    path = Path(str(get_setting(db, "provisioning.firmware_dir"))) / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="application/octet-stream")


@prov_router.get("/directory.csv")
def prov_directory_csv(request: Request, db: Session = Depends(get_db)) -> Response:
    _gate(request, db)
    return Response(pv.directory_csv(db), media_type="text/csv; charset=utf-8")


@prov_router.get("/{filename}")
def prov_file(filename: str, request: Request, db: Session = Depends(get_db)) -> Response:
    ip = _gate(request, db)
    m = re.search(r"[0-9A-Fa-f]{12}", filename)
    device = None
    if m:
        device = db.scalar(
            select(Device).where(Device.mac == m.group(0).lower(), Device.is_deleted.is_(False))
        )
    model = db.get(PhoneModel, device.model_id) if device else None
    if (
        device is None
        or model is None
        or pv.file_name(model, device.mac).lower() != filename.lower()
    ):
        raise HTTPException(404)
    try:
        text = pv.render_device(db, device, model, request.headers.get("host"))
    except pv.ConfigError as e:
        raise HTTPException(409, str(e)) from e
    device.last_fetch_at = clock.utcnow()
    device.last_ip = ip
    fw = pv.firmware_from_agent(request.headers.get("user-agent"))
    if fw:
        device.firmware = fw
    db.commit()
    return Response(text, media_type=model.content_type)


# ---- шаблоны кнопок для отделов ------------------------------------------------------------------


class KeyTemplateIn(BaseModel):
    name: str
    description: str | None = None
    items: list[KeyIn] = []

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 128:
            raise ValueError("Название: от 1 до 128 знаков")
        return v


def _template_view(db: Session, t: KeyTemplate) -> dict[str, Any]:
    items = db.scalars(
        select(KeyTemplateItem)
        .where(KeyTemplateItem.template_id == t.id)
        .order_by(KeyTemplateItem.position)
    )
    used = db.scalar(
        select(func.count())
        .select_from(Device)
        .where(Device.key_template_id == t.id, Device.is_deleted.is_(False))
    )
    return {
        "id": t.id,
        "name": t.name,
        "description": t.description,
        "devices": used,
        "items": [
            {"position": i.position, "number": i.number, "label": i.label, "mode": i.mode}
            for i in items
        ],
    }


def _set_items(db: Session, t: KeyTemplate, items: list[KeyIn]) -> None:
    positions = [i.position for i in items]
    if len(set(positions)) != len(positions):
        raise HTTPException(422, "Кнопки повторяются")
    if any(not 1 <= p <= 200 for p in positions):
        raise HTTPException(422, "Номер кнопки: от 1 до 200")
    db.execute(delete(KeyTemplateItem).where(KeyTemplateItem.template_id == t.id))
    for i in items:
        db.add(
            KeyTemplateItem(
                template_id=t.id, position=i.position, number=i.number, label=i.label, mode=i.mode
            )
        )


@router.get("/key-templates")
def list_key_templates(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        _template_view(ctx.db, t)
        for t in ctx.db.scalars(select(KeyTemplate).order_by(KeyTemplate.name))
    ]


@router.post("/key-templates", status_code=201)
def create_key_template(body: KeyTemplateIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    t = KeyTemplate(name=body.name, description=body.description, updated_by=ctx.user.id)
    ctx.db.add(t)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Шаблон с таким названием уже есть") from e
    _set_items(ctx.db, t, body.items)
    write_audit(
        ctx.db, "key_template_created", user_id=ctx.user.id, object_type="key_template",
        object_id=t.id, details={"name": t.name}, ip=ctx.ip,
    )  # fmt: skip
    ctx.db.commit()
    return _template_view(ctx.db, t)


def _template_or_404(ctx: Ctx, tid: int) -> KeyTemplate:
    t = ctx.db.get(KeyTemplate, tid)
    if t is None:
        raise HTTPException(404, "Шаблон кнопок не найден")
    return t


@router.put("/key-templates/{tid}")
def update_key_template(tid: int, body: KeyTemplateIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    t = _template_or_404(ctx, tid)
    t.name, t.description, t.updated_by = body.name, body.description, ctx.user.id
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Шаблон с таким названием уже есть") from e
    _set_items(ctx.db, t, body.items)
    write_audit(
        ctx.db, "key_template_changed", user_id=ctx.user.id, object_type="key_template",
        object_id=t.id, details={"name": t.name}, ip=ctx.ip,
    )  # fmt: skip
    ctx.db.commit()
    return _template_view(ctx.db, t)


@router.delete("/key-templates/{tid}")
def delete_key_template(tid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    t = _template_or_404(ctx, tid)
    write_audit(
        ctx.db, "key_template_deleted", user_id=ctx.user.id, object_type="key_template",
        object_id=t.id, details={"name": t.name}, ip=ctx.ip,
    )  # fmt: skip
    ctx.db.delete(t)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- прошивки -----------------------------------------------------------------------------------


@router.put("/phone-models/{mid}/firmware")
async def upload_firmware(
    mid: int, request: Request, name: str = Query(...), ctx: Ctx = Depends(edit)
) -> dict[str, Any]:
    """Загрузка файла прошивки в тело запроса. Имя должно совпадать с тем, что запрашивает
    аппарат (для GXP — имя из документации Grandstream, для GRP — любое)."""
    m = _model_or_404(ctx, mid)
    if not pv.FIRMWARE_FILE_RE.match(name):
        raise HTTPException(422, "Имя файла: латиница, цифры, точка, дефис, подчёркивание")
    folder = Path(str(get_setting(ctx.db, "provisioning.firmware_dir")))
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".upload-")
    except OSError as e:
        raise HTTPException(500, f"Папка прошивок недоступна: {e.strerror}") from e
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > FIRMWARE_MAX_BYTES:
                    raise HTTPException(413, "Файл больше 128 МБ")
                f.write(chunk)
        if size == 0:
            raise HTTPException(422, "Пустой файл")
        os.replace(tmp, folder / name)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    m.firmware_file, m.updated_by = name, ctx.user.id
    write_audit(
        ctx.db, "firmware_uploaded", user_id=ctx.user.id, object_type="phone_model",
        object_id=m.id, details={"file": name, "bytes": size}, ip=ctx.ip,
    )  # fmt: skip
    ctx.db.commit()
    return _model_view(ctx.db, m)


@router.delete("/phone-models/{mid}/firmware")
def delete_firmware(mid: int, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    m = _model_or_404(ctx, mid)
    name = m.firmware_file
    if name:
        m.firmware_file, m.updated_by = None, ctx.user.id
        ctx.db.flush()
        if not ctx.db.scalar(
            select(func.count()).select_from(PhoneModel).where(PhoneModel.firmware_file == name)
        ):
            (Path(str(get_setting(ctx.db, "provisioning.firmware_dir"))) / name).unlink(
                missing_ok=True
            )
        write_audit(
            ctx.db, "firmware_deleted", user_id=ctx.user.id, object_type="phone_model",
            object_id=m.id, details={"file": name}, ip=ctx.ip,
        )  # fmt: skip
        ctx.db.commit()
    return _model_view(ctx.db, m)


# ---- перезагрузка аппаратов ---------------------------------------------------------------------


class RebootIn(BaseModel):
    ids: list[int] = []
    all: bool = False  # все устройства, которым можно отправить команду
    force: bool = False  # перезагрузить и тех, кто сейчас разговаривает


@router.post("/devices/reboot")
def reboot_devices(body: RebootIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Перезагрузка пачками: размер пачки и пауза между ними — в настройках «Телефоны»."""
    if not body.ids and not body.all:
        raise HTTPException(422, "Не выбрано ни одного устройства")
    if rs.is_running():
        raise HTTPException(409, "Перезагрузка уже идёт; дождитесь её окончания")
    db = ctx.db
    jobs, skipped = rs.collect(db, None if body.all else body.ids, body.force)
    size = int(get_setting(db, "provisioning.reboot_batch_size"))
    pause = int(get_setting(db, "provisioning.reboot_pause_seconds"))
    write_audit(
        db, "devices_reboot_started", user_id=ctx.user.id, object_type="device",
        details={"queued": len(jobs), "skipped": skipped, "force": body.force, "all": body.all,
                 "batch": size, "pause": pause}, ip=ctx.ip,
    )  # fmt: skip
    db.commit()
    if jobs:
        from nodus import deps

        engine, user_id, ip = deps.get_engine(), ctx.user.id, ctx.ip
        rs.begin()
        pv.spawn(lambda: rs.run(engine, jobs, size, pause, "devices_reboot_done", user_id, ip))
    return {
        "queued": len(jobs),
        "skipped": skipped,
        "batch": size,
        "pause": pause,
        "seconds": rs.estimate_seconds(len(jobs), size, pause),
    }


class RebootScheduleIn(BaseModel):
    enabled: bool
    days: list[str]
    time: str
    batch_size: int
    pause_seconds: int

    @field_validator("days")
    @classmethod
    def _days(cls, v: list[str]) -> list[str]:
        if not v or any(x not in rs.WEEKDAYS for x in v):
            raise ValueError("Дни недели: пн, вт, ср, чт, пт, сб, вс (хотя бы один)")
        return [d for d in rs.WEEKDAYS if d in v]

    @field_validator("time")
    @classmethod
    def _time(cls, v: str) -> str:
        if not rs.TIME_RE.fullmatch(v):
            raise ValueError("Время в формате ЧЧ:ММ, например 03:00")
        return v

    @field_validator("batch_size")
    @classmethod
    def _batch(cls, v: int) -> int:
        if not 1 <= v <= 50:
            raise ValueError("Размер пачки от 1 до 50")
        return v

    @field_validator("pause_seconds")
    @classmethod
    def _pause(cls, v: int) -> int:
        if not 1 <= v <= 300:
            raise ValueError("Пауза между пачками от 1 до 300 секунд")
        return v


def _schedule_view(db: Session) -> dict[str, Any]:
    return {
        "enabled": bool(get_setting(db, "provisioning.reboot_schedule_enabled")),
        "days": list(get_setting(db, "provisioning.reboot_days")),
        "time": str(get_setting(db, "provisioning.reboot_time")),
        "batch_size": int(get_setting(db, "provisioning.reboot_batch_size")),
        "pause_seconds": int(get_setting(db, "provisioning.reboot_pause_seconds")),
        "last_run": str(get_setting(db, "provisioning.reboot_last_run")) or None,
    }


@router.get("/phone-reboot-schedule")
def reboot_schedule(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return _schedule_view(ctx.db)


@router.put("/phone-reboot-schedule")
def set_reboot_schedule(body: RebootScheduleIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    db = ctx.db
    before = _schedule_view(db)
    values = {
        "provisioning.reboot_schedule_enabled": body.enabled,
        "provisioning.reboot_days": body.days,
        "provisioning.reboot_time": body.time,
        "provisioning.reboot_batch_size": body.batch_size,
        "provisioning.reboot_pause_seconds": body.pause_seconds,
    }
    for key, value in values.items():
        row = db.scalar(select(Setting).where(Setting.key == key))
        row.value = value
    after = _schedule_view(db)
    write_audit(
        db, "devices_reboot_schedule", user_id=ctx.user.id, object_type="setting",
        details={"before": before, "after": after}, ip=ctx.ip,
    )  # fmt: skip
    db.commit()
    return after


COMMAND_LIMIT = 30  # аппаратов за одну команду: запросы идут по очереди, каждый до 5 с
COMMAND_NAMES = {*pv.PHONE_COMMANDS, "dial", "sync"}


class CommandIn(BaseModel):
    ids: list[int]
    command: str
    number: str | None = None  # для «Позвонить с аппарата»
    confirm: bool = False  # для необратимых команд (сброс до заводских)

    @field_validator("command")
    @classmethod
    def _c(cls, v: str) -> str:
        if v not in COMMAND_NAMES:
            raise ValueError("Неизвестная команда")
        return v

    @field_validator("number")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if v and not KEY_NUMBER.match(v):
            raise ValueError("Номер: цифры, * и #")
        return v or None


def _ami_check_sync(numbers: list[str]) -> list[tuple[str, str | None]]:
    """SIP NOTIFY check-sync: телефон заново заберёт настройку без перезагрузки."""
    import asyncio

    from nodus.dispatch_service import ami_factory

    async def run() -> list[tuple[str, str | None]]:
        ami = ami_factory()
        out: list[tuple[str, str | None]] = []
        await ami.connect()
        try:
            for n in numbers:
                res = await ami.action(
                    "PJSIPNotify", Endpoint=n, Variable="Event=check-sync;reboot=false"
                )
                err = None if res.get("Response") == "Success" else res.get("Message", "ошибка")
                out.append((n, err))
        finally:
            await ami.close()
        return out

    return asyncio.run(run())


@router.post("/devices/command")
def device_command(body: CommandIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Команды телефонам: обновить настройку, завершить вызов, позвонить, DND, блокировка, статус,
    сброс. Пароль администратора берётся из модели; каждый запуск пишется в журнал действий."""
    if not body.ids:
        raise HTTPException(422, "Не выбрано ни одного устройства")
    if len(body.ids) > COMMAND_LIMIT:
        raise HTTPException(422, f"За раз не больше {COMMAND_LIMIT} аппаратов")
    if body.command == "dial" and (not body.number or len(body.ids) != 1):
        raise HTTPException(422, "Позвонить можно с одного аппарата на указанный номер")
    if body.command == "reset" and not body.confirm:
        raise HTTPException(422, "Сброс до заводских настроек нужно подтвердить")
    db = ctx.db
    models = {m.id: m for m in db.scalars(select(PhoneModel))}
    exts = {e.id: e.number for e in db.scalars(select(Extension))}
    results: list[dict[str, Any]] = []
    sync_jobs: list[tuple[Device, str]] = []
    busy = rs.busy_numbers(db) if body.command == "sync" else set()
    for d in db.scalars(
        select(Device)
        .where(Device.id.in_(body.ids), Device.is_deleted.is_(False))
        .order_by(Device.mac)
    ):
        row: dict[str, Any] = {
            "device_id": d.id, "mac": pv.display_mac(d.mac), "ok": False, "error": None, "text": "",
        }  # fmt: skip
        results.append(row)
        if (models[d.model_id].vendor or "").lower() == "fanvil":
            if body.command != "sync":
                row["error"] = "Для Fanvil пока подтверждено только обновление настройки"
                continue
            if not body.confirm:
                row["error"] = "Fanvil может перезагрузиться: подтвердите обновление настройки"
                continue
            if {exts.get(d.extension_id), exts.get(d.extension2_id)} & busy - {None}:
                row["error"] = "На телефоне идёт разговор: повторите после завершения"
                continue
        if body.command == "sync":
            num = exts.get(d.extension_id)
            if num:
                sync_jobs.append((d, num))
            else:
                row["error"] = "Нет добавочного: телефону некуда отправить команду"
            continue
        enc = (models[d.model_id].params or {}).get("admin_password_enc")
        if not d.last_ip:
            row["error"] = "Телефон ещё не получал настройку: адрес неизвестен"
        elif not enc:
            row["error"] = "Не задан пароль администратора модели"
        elif body.command == "dial":
            ok, err, text = pv.phone_api(
                d.last_ip, pv.decrypt(enc), "api-make_call", {"phonenumber": body.number or ""}
            )
            row.update(ok=ok, error=err, text=text)
        else:
            script, params = pv.PHONE_COMMANDS[body.command]
            ok, err, text = pv.phone_api(d.last_ip, pv.decrypt(enc), script, params)
            row.update(ok=ok, error=err, text=text)
    if sync_jobs:
        try:
            done = dict(_ami_check_sync([n for _, n in sync_jobs]))
        except Exception as e:  # noqa: BLE001 — AMI недоступен: показываем причину, а не падаем
            done = {n: f"Нет связи с Asterisk: {str(e)[:120]}" for _, n in sync_jobs}
        by_id = {d.id: done.get(n) for d, n in sync_jobs}
        for row in results:
            if row["device_id"] in by_id:
                err = by_id[row["device_id"]]
                row["ok"], row["error"] = err is None, err
    write_audit(
        db,
        "devices_command",
        user_id=ctx.user.id,
        object_type="device",
        details={
            "command": body.command,
            "number": body.number if body.command == "dial" else None,
            "ok": sum(1 for r in results if r["ok"]),
            "failed": [{"mac": r["mac"], "error": r["error"]} for r in results if not r["ok"]],
        },
        ip=ctx.ip,
    )
    db.commit()
    return {"command": body.command, "results": results}


# ---- импорт списка аппаратов ---------------------------------------------------------------------


class ImportIn(BaseModel):
    text: str
    model_id: int | None = None  # модель для строк без колонки «модель»
    dry_run: bool = True

    @field_validator("text")
    @classmethod
    def _t(cls, v: str) -> str:
        if len(v) > 2_000_000:
            raise ValueError("Файл больше 2 МБ")
        return v


_HEAD = {
    "mac": "mac",
    "номер": "number",
    "number": "number",
    "добавочный": "number",
    "extension": "number",
    "модель": "model",
    "model": "model",
    "шаблон": "model",
    "template": "model",
    "примечание": "note",
    "note": "note",
    "имя": "name",
    "name": "name",
    "сотрудник": "employee",
    "employee": "employee",
    "профиль": "profile",
    "profile": "profile",
}


def parse_device_csv(text: str) -> list[dict[str, str]]:
    text = text.lstrip("﻿")
    sample = text[:2000]
    delim = max(";,\t", key=sample.count)
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if not rows:
        return []
    cols = [_HEAD.get(c.strip().lower()) for c in rows[0]]
    if "mac" not in cols:
        raise HTTPException(422, "Первая строка должна содержать заголовки; нужна колонка MAC")
    out = []
    for line_no, r in enumerate(rows[1:], start=2):
        rec = {c: r[i].strip() for i, c in enumerate(cols) if c and i < len(r)}
        rec["_line"] = str(line_no)
        out.append(rec)
    return out


@router.post("/devices/import")
def import_devices(body: ImportIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Пакетное добавление: колонки MAC, номер, модель (и необязательно примечание).
    По умолчанию только проверка (dry_run); существующий MAC обновляется."""
    db = ctx.db
    rows = parse_device_csv(body.text)
    if len(rows) > 5000:
        raise HTTPException(422, "Не больше 5000 строк за раз")
    models = {
        m.name.casefold(): m
        for m in db.scalars(select(PhoneModel).where(PhoneModel.is_deleted.is_(False)))
    }
    default_model = db.get(PhoneModel, body.model_id) if body.model_id else None
    if body.model_id and default_model is None:
        raise HTTPException(422, "Нет такой модели телефона")
    exts = {
        e.number: e for e in db.scalars(select(Extension).where(Extension.is_deleted.is_(False)))
    }
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    counts = {"created": 0, "updated": 0, "errors": 0}
    for rec in rows:
        line = int(rec["_line"])
        item: dict[str, Any] = {
            "line": line,
            "mac": rec.get("mac", ""),
            "status": "ok",
            "message": "",
        }
        try:
            mac = pv.normalize_mac(rec.get("mac", ""))
            item["mac"] = pv.display_mac(mac)
            if mac in seen:
                raise HTTPException(422, "MAC повторяется в файле")
            seen.add(mac)
            model = (
                models.get(rec.get("model", "").casefold()) if rec.get("model") else default_model
            )
            if model is None:
                raise HTTPException(
                    422, f"Неизвестная модель «{rec.get('model', '')}»" if rec.get("model")
                    else "Не указана модель",
                )  # fmt: skip
            number = rec.get("number") or None
            ext = exts.get(number) if number else None
            if number and ext is None:
                item["message"] = f"Номер {number} не найден — устройство без привязки"
                item["status"] = "warning"
            current = db.scalar(
                select(Device).where(Device.mac == mac, Device.is_deleted.is_(False))
            )
            din = DeviceIn(
                mac=mac, model_id=model.id, extension_id=ext.id if ext else None,
                note=rec.get("note") or (current.note if current else None),
                extension2_id=current.extension2_id if current and ext else None,
                key_template_id=current.key_template_id if current else None,
            )  # fmt: skip
            check_device(ctx, din, current)
            if not body.dry_run:
                if current is None:
                    d = Device(
                        mac=mac, model_id=model.id, extension_id=din.extension_id, note=din.note,
                        updated_by=ctx.user.id,
                    )  # fmt: skip
                    db.add(d)
                    db.flush()
                else:
                    current.model_id, current.extension_id = model.id, din.extension_id
                    current.note, current.updated_by = din.note, ctx.user.id
            item["action"] = "update" if current else "create"
            counts["updated" if current else "created"] += 1
        except HTTPException as e:
            item.update(status="error", message=str(e.detail))
            counts["errors"] += 1
        except ValueError as e:
            item.update(status="error", message=str(e))
            counts["errors"] += 1
        result.append(item)
    if not body.dry_run:
        write_audit(
            db, "devices_imported", user_id=ctx.user.id, object_type="device",
            details=counts, ip=ctx.ip,
        )  # fmt: skip
        db.commit()
    return {"dry_run": body.dry_run, **counts, "rows": result}
