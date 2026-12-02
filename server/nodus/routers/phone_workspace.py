"""Подключение, карточка, профили, пакетное назначение и замена телефонов."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from nodus import clock, phone_catalog
from nodus import provisioning as pv
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission, resolve
from nodus.models import (
    Device,
    DeviceKey,
    DirectoryEntry,
    Extension,
    KeyTemplate,
    PhoneModel,
    PsContact,
)
from nodus.models.phones import PhoneProfile
from nodus.phone_profiles import effective_params, validate_overrides
from nodus.routers import extensions, phones

router = APIRouter(prefix="/api/phone-workspace", tags=["phone-workspace"])
edit = require_permission("devices.edit")


def profile_view(db, p: PhoneProfile) -> dict[str, Any]:  # noqa: ANN001
    return {
        "id": p.id,
        "name": p.name,
        "description": p.description,
        "params": p.params,
        "key_template_id": p.key_template_id,
        "devices": db.scalar(
            select(func.count())
            .select_from(Device)
            .where(Device.profile_id == p.id, Device.is_deleted.is_(False))
        ),
    }


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(None, max_length=2000)
    params: dict[str, Any] = {}
    key_template_id: int | None = None

    @field_validator("name")
    @classmethod
    def name_ok(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Укажите название профиля")
        return v.strip()

    @field_validator("params")
    @classmethod
    def params_ok(cls, v: dict[str, Any]) -> dict[str, Any]:
        return validate_overrides(v)


@router.get("/profiles")
def profiles(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        profile_view(ctx.db, p)
        for p in ctx.db.scalars(select(PhoneProfile).order_by(PhoneProfile.name))
    ]


def save_profile(body: ProfileIn, ctx: Ctx, pid: int | None = None) -> dict[str, Any]:
    p = ctx.db.get(PhoneProfile, pid) if pid else PhoneProfile()
    if p is None:
        raise HTTPException(404, "Профиль не найден")
    if body.key_template_id and ctx.db.get(KeyTemplate, body.key_template_id) is None:
        raise HTTPException(422, "Набор клавиш не найден")
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    p.updated_by = ctx.user.id
    ctx.db.add(p)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        raise HTTPException(409, "Профиль с таким названием уже есть") from e
    write_audit(
        ctx.db,
        "phone_profile_saved",
        user_id=ctx.user.id,
        object_type="phone_profile",
        object_id=p.id,
        ip=ctx.ip,
        details={"name": p.name, "params": p.params},
    )
    ctx.db.commit()
    return profile_view(ctx.db, p)


@router.post("/profiles", status_code=201)
def create_profile(body: ProfileIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return save_profile(body, ctx)


@router.put("/profiles/{pid}")
def update_profile(pid: int, body: ProfileIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return save_profile(body, ctx, pid)


@router.delete("/profiles/{pid}")
def delete_profile(pid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    p = ctx.db.get(PhoneProfile, pid)
    if p is None:
        raise HTTPException(404, "Профиль не найден")
    if ctx.db.scalar(
        select(Device.id).where(Device.profile_id == pid, Device.is_deleted.is_(False)).limit(1)
    ):
        raise HTTPException(409, "Профиль назначен устройствам; сначала снимите назначение")
    ctx.db.delete(p)
    write_audit(
        ctx.db,
        "phone_profile_deleted",
        user_id=ctx.user.id,
        object_type="phone_profile",
        object_id=pid,
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"status": "ok"}


@router.get("/options")
def options(request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _, perms = resolve(request, ctx.db)
    employees = []
    if "extensions.edit" in perms:
        employees = [
            {
                "id": e.id,
                "name": e.full_name,
                "extension_id": e.extension_id,
                "department": e.department,
            }
            for e in ctx.db.scalars(
                select(DirectoryEntry)
                .where(DirectoryEntry.is_deleted.is_(False), DirectoryEntry.status == "active")
                .order_by(DirectoryEntry.full_name)
            )
        ]
    return {
        "employees": employees,
        "can_create_extension": "extensions.edit" in perms,
        "extensions": [
            {"id": e.id, "number": e.number, "name": e.name}
            for e in ctx.db.scalars(
                select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
            )
        ],
    }


class ConnectIn(phones.DeviceIn):
    new_extension: extensions.ExtensionIn | None = None
    employee_id: int | None = None


@router.post("/connect", status_code=201)
def connect(body: ConnectIn, request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    _, perms = resolve(request, ctx.db)
    if (body.new_extension or body.employee_id) and "extensions.edit" not in perms:
        raise HTTPException(
            403, "Для создания номера и назначения сотрудника нужно право extensions.edit"
        )
    if body.new_extension and body.extension_id:
        raise HTTPException(422, "Выберите существующий номер или создайте новый")
    existing = ctx.db.scalar(
        select(Device).where(Device.mac == body.mac, Device.is_deleted.is_(False))
    )
    if existing and existing.extension_id:
        raise HTTPException(409, "Телефон уже назначен; откройте его карточку")
    eid = body.extension_id
    if body.new_extension:
        ext, _ = extensions.create_row(ctx, body.new_extension)
        eid = ext.id
    if not eid:
        raise HTTPException(422, "Выберите добавочный номер")
    if body.employee_id:
        employee = ctx.db.get(DirectoryEntry, body.employee_id)
        if employee is None or employee.is_deleted or employee.status != "active":
            raise HTTPException(422, "Сотрудник не найден или уволен")
        if employee.extension_id and employee.extension_id != eid:
            raise HTTPException(409, "У сотрудника другой номер; измените назначение в справочнике")
        employee.extension_id, employee.updated_by = eid, ctx.user.id
        write_audit(
            ctx.db,
            "directory_phone_assigned",
            user_id=ctx.user.id,
            object_type="directory",
            object_id=employee.id,
            details={"extension_id": eid},
            ip=ctx.ip,
        )
    data = body.model_dump(exclude={"new_extension", "employee_id"})
    data["extension_id"] = eid
    d = phones.save_device(ctx, phones.DeviceIn(**data), existing)
    ctx.db.commit()
    return phones.device_views(ctx.db, [d])[0]


def device_body(ctx: Ctx, d: Device) -> dict[str, Any]:
    return {
        "mac": d.mac,
        "model_id": d.model_id,
        "extension_id": d.extension_id,
        "extension2_id": d.extension2_id,
        "key_template_id": d.key_template_id,
        "profile_id": d.profile_id,
        "params": d.params,
        "modules": d.modules,
        "note": d.note,
        "keys": [
            {"position": k.position, "number": k.number, "label": k.label, "mode": k.mode}
            for k in ctx.db.scalars(select(DeviceKey).where(DeviceKey.device_id == d.id))
        ],
    }


@router.get("/devices/{did}")
def overview(did: int, request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    d = phones.device_or_404(ctx, did)
    model = ctx.db.get(PhoneModel, d.model_id)
    ext = ctx.db.get(Extension, d.extension_id) if d.extension_id else None
    params = effective_params(ctx.db, d, model)
    params.pop("admin_password_enc", None)
    contacts = list(
        ctx.db.scalars(
            select(PsContact).where(
                PsContact.endpoint == (ext.number if ext else ""),
                PsContact.expiration_time > int(clock.utcnow().timestamp()),
            )
        )
    )
    # Via address is observed by Asterisk. Matching it can still be ambiguous behind NAT.
    matches = [c for c in contacts if d.last_ip and c.via_addr == d.last_ip]
    siblings = (
        ctx.db.scalar(
            select(func.count())
            .select_from(Device)
            .where(
                Device.extension_id == d.extension_id,
                Device.is_deleted.is_(False),
                Device.last_ip == d.last_ip,
            )
        )
        if d.last_ip
        else 0
    )
    registration = "matched" if matches and siblings == 1 else "extension" if contacts else "none"
    checks = [
        {
            "code": "assignment",
            "ok": bool(ext and ext.status == "active"),
            "message": "Номер назначен и включён"
            if ext and ext.status == "active"
            else "Назначьте активный номер",
        }
    ]
    try:
        pv.render_device(ctx.db, d, model, request.headers.get("host"))
        checks.append({"code": "configuration", "ok": True, "message": "Конфигурация собирается"})
    except pv.ConfigError as e:
        checks.append({"code": "configuration", "ok": False, "message": str(e)})
    checks.extend(
        [
            {
                "code": "fetch",
                "ok": bool(d.last_fetch_at),
                "message": "Телефон запрашивал настройку"
                if d.last_fetch_at
                else "Настройку ещё не запрашивал: проверьте сервер настройки и разрешённую сеть",
            },
            {
                "code": "registration",
                "ok": registration == "matched",
                "message": "Регистрация с последнего IP телефона; за NAT адрес может быть общим"
                if registration == "matched"
                else "Номер зарегистрирован, но аппарат по IP однозначно не определён"
                if contacts
                else "Регистрации нет: проверьте SIP-адрес, пароль и доступность станции",
            },
        ]
    )
    profile = ctx.db.get(PhoneProfile, d.profile_id) if d.profile_id else None
    _, perms = resolve(request, ctx.db)
    employees = []
    if "extensions.edit" in perms and ext:
        employees = [
            {"id": e.id, "name": e.full_name, "department": e.department}
            for e in ctx.db.scalars(
                select(DirectoryEntry).where(
                    DirectoryEntry.extension_id == ext.id, DirectoryEntry.is_deleted.is_(False)
                )
            )
        ]
    hp = pv.host_path(ctx.db, request.headers.get("host"))
    return {
        "device": phones.device_views(ctx.db, [d])[0],
        "employees": employees,
        "effective_params": params,
        "model_params": pv.public_params(model.params),
        "profile_params": profile.params if profile else {},
        "checks": checks,
        "registration": registration,
        "registrations": len(contacts),
        "config_server": f"{hp}/prov" if hp else "",
        "checked_at": clock.utcnow().isoformat(),
    }


class BatchRow(BaseModel):
    mac: str
    model_id: int
    extension_id: int | None = None
    profile_id: int | None = None
    employee_id: int | None = None

    @field_validator("mac")
    @classmethod
    def mac_ok(cls, v: str) -> str:
        return pv.normalize_mac(v)


class AssignCsvIn(BaseModel):
    text: str = Field(max_length=2_000_000)
    model_id: int | None = None


@router.post("/assign/parse")
def parse_assignment(
    body: AssignCsvIn, request: Request, ctx: Ctx = Depends(edit)
) -> dict[str, Any]:
    _, perms = resolve(request, ctx.db)
    rows = phones.parse_device_csv(body.text)
    if len(rows) > 100:
        raise HTTPException(422, "За один раз не больше 100 телефонов")
    models = {
        m.name.casefold(): m.id
        for m in ctx.db.scalars(select(PhoneModel).where(PhoneModel.is_deleted.is_(False)))
    }
    profiles = {p.name.casefold(): p.id for p in ctx.db.scalars(select(PhoneProfile))}
    exts = {
        e.number: e.id
        for e in ctx.db.scalars(select(Extension).where(Extension.is_deleted.is_(False)))
    }
    employees: dict[str, list[DirectoryEntry]] = {}
    if "extensions.edit" in perms:
        for e in ctx.db.scalars(
            select(DirectoryEntry).where(
                DirectoryEntry.is_deleted.is_(False), DirectoryEntry.status == "active"
            )
        ):
            employees.setdefault(e.full_name.casefold(), []).append(e)
    result, errors = [], []
    for row in rows:
        try:
            mac = pv.normalize_mac(row.get("mac", ""))
            model = (
                models.get(row.get("model", "").casefold()) if row.get("model") else body.model_id
            )
            if not model or model not in models.values():
                raise ValueError("Неизвестная модель")
            eid = exts.get(row.get("number", ""))
            if row.get("number") and not eid:
                raise ValueError("Номер не найден")
            pid = profiles.get(row.get("profile", "").casefold())
            if row.get("profile") and not pid:
                raise ValueError("Профиль не найден")
            employee_id = None
            if row.get("employee"):
                if "extensions.edit" not in perms:
                    raise HTTPException(403, "Нет права назначения сотрудника")
                found = employees.get(row["employee"].casefold(), [])
                if len(found) != 1:
                    raise ValueError(
                        "Сотрудник не найден или ФИО неоднозначно; выберите его в таблице"
                    )
                employee_id = found[0].id
                eid = eid or found[0].extension_id
            result.append(
                {
                    "mac": mac,
                    "model_id": model,
                    "extension_id": eid,
                    "profile_id": pid,
                    "employee_id": employee_id,
                }
            )
        except ValueError as e:
            errors.append({"line": row["_line"], "message": str(e)})
    return {"rows": result, "errors": errors}


class BatchIn(BaseModel):
    rows: list[BatchRow] = Field(min_length=1, max_length=100)
    dry_run: bool = True
    token: str | None = None


def batch_token(ctx: Ctx, body: BatchIn, rows: list[Device]) -> str:
    # Detect changes since preview, including capacity and model/profile modifications.
    state = {
        "rows": [r.model_dump() for r in body.rows],
        "keys": [
            (k.id, k.device_id, k.position, k.number, k.label, k.mode)
            for k in ctx.db.scalars(select(DeviceKey).order_by(DeviceKey.id))
        ],
        "devices": [(d.id, str(d.updated_at), d.is_deleted) for d in rows],
        "extensions": [
            (e.id, str(e.updated_at))
            for e in ctx.db.scalars(select(Extension).order_by(Extension.id))
        ],
        "models": [
            (m.id, str(m.updated_at))
            for m in ctx.db.scalars(
                select(PhoneModel).where(PhoneModel.is_deleted.is_(False)).order_by(PhoneModel.id)
            )
        ],
        "profiles": [
            (p.id, str(p.updated_at))
            for p in ctx.db.scalars(select(PhoneProfile).order_by(PhoneProfile.id))
        ],
        "employees": [
            (e.id, str(e.updated_at))
            for e in ctx.db.scalars(select(DirectoryEntry).order_by(DirectoryEntry.id))
        ],
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


@router.post("/assign")
def assign(body: BatchIn, request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    if len({r.mac for r in body.rows}) != len(body.rows):
        raise HTTPException(422, "MAC повторяется в таблице")
    _, perms = resolve(request, ctx.db)
    # Same lock order for all bulk assignments. Serializes capacity checks with replacement/connect.
    ctx.db.scalars(select(Extension).order_by(Extension.id).with_for_update()).all()
    devices = list(ctx.db.scalars(select(Device).order_by(Device.id).with_for_update()))
    token = batch_token(ctx, body, devices)
    if not body.dry_run and token != body.token:
        raise HTTPException(409, "Данные изменились; выполните предпросмотр заново")
    result = []
    macs = {r.mac for r in body.rows}
    originals = {d.id: device_body(ctx, d) for d in devices if not d.is_deleted and d.mac in macs}
    transaction = ctx.db.begin_nested()
    try:
        for d in devices:
            if not d.is_deleted and d.mac in macs:
                d.extension_id = d.extension2_id = None
        ctx.db.flush()
        for row in body.rows:
            d = next((d for d in devices if not d.is_deleted and d.mac == row.mac), None)
            data = dict(originals[d.id]) if d else {}
            data.update(row.model_dump(exclude={"employee_id"}))
            if not row.extension_id:
                data["extension2_id"] = None
            if row.employee_id:
                if not row.extension_id:
                    raise HTTPException(422, "Для сотрудника выберите номер")
                if "extensions.edit" not in perms:
                    raise HTTPException(
                        403, "Нужно право extensions.edit для назначения сотрудника"
                    )
                employee = ctx.db.get(DirectoryEntry, row.employee_id)
                if not employee or employee.is_deleted or employee.status != "active":
                    raise HTTPException(422, "Сотрудник не найден или уволен")
                if employee.extension_id and employee.extension_id != row.extension_id:
                    raise HTTPException(409, "У сотрудника другой номер")
                employee.extension_id, employee.updated_by = row.extension_id, ctx.user.id
                write_audit(
                    ctx.db,
                    "directory_phone_assigned",
                    user_id=ctx.user.id,
                    object_type="directory",
                    object_id=employee.id,
                    details={"extension_id": row.extension_id},
                    ip=ctx.ip,
                )
            phones.save_device(ctx, phones.DeviceIn(**data), d)
            ctx.db.flush()
            result.append(
                {
                    "mac": pv.display_mac(row.mac),
                    "action": "update" if d else "create",
                    "before_number": ctx.db.get(Extension, originals[d.id]["extension_id"]).number
                    if d and originals[d.id]["extension_id"]
                    else None,
                    "number": ctx.db.get(Extension, row.extension_id).number
                    if row.extension_id
                    else None,
                    "model": ctx.db.get(PhoneModel, row.model_id).name,
                    "profile": ctx.db.get(PhoneProfile, row.profile_id).name
                    if row.profile_id
                    else None,
                }
            )
        if body.dry_run:
            transaction.rollback()
        else:
            transaction.commit()
            write_audit(
                ctx.db,
                "phones_assigned",
                user_id=ctx.user.id,
                details={"count": len(result)},
                ip=ctx.ip,
            )
            ctx.db.commit()
    except Exception:
        if transaction.is_active:
            transaction.rollback()
        raise
    return {"dry_run": body.dry_run, "token": token, "rows": result}


class ReplaceIn(BaseModel):
    mac: str
    model_id: int
    drop_incompatible: bool = False
    dry_run: bool = True
    token: str | None = None

    @field_validator("mac")
    @classmethod
    def mac_ok(cls, v: str) -> str:
        return pv.normalize_mac(v)


@router.post("/devices/{did}/replace")
def replace(did: int, body: ReplaceIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ctx.db.scalars(select(Extension).order_by(Extension.id).with_for_update()).all()
    old = ctx.db.scalar(select(Device).where(Device.id == did).with_for_update())
    if old is None or old.is_deleted:
        raise HTTPException(404, "Устройство не найдено")
    if old.mac == body.mac:
        raise HTTPException(422, "Укажите MAC нового аппарата")
    target = ctx.db.scalar(
        select(Device).where(Device.mac == body.mac, Device.is_deleted.is_(False)).with_for_update()
    )
    if target and (target.extension_id or target.extension2_id):
        raise HTTPException(409, "Новый аппарат уже назначен")
    model = ctx.db.get(PhoneModel, body.model_id)
    if not model or model.is_deleted:
        raise HTTPException(422, "Модель не найдена")
    data = device_body(ctx, old)
    same_model = old.model_id == model.id
    modules = old.modules if same_model else 0
    limit = phone_catalog.key_limit(model, modules)
    incompatible = [k for k in data["keys"] if k["position"] > limit]
    token = hashlib.sha256(
        json.dumps(
            [
                data,
                str(old.updated_at),
                str(model.updated_at),
                target.id if target else None,
                str(target.updated_at) if target else None,
                body.mac,
                body.model_id,
                body.drop_incompatible,
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    if not body.dry_run and body.token != token:
        raise HTTPException(409, "Данные изменились; проверьте замену заново")
    if not body.dry_run and incompatible and not body.drop_incompatible:
        raise HTTPException(422, "Есть несовместимые клавиши; подтвердите их пропуск")
    if body.dry_run:
        return {
            "dry_run": True,
            "token": token,
            "incompatible": incompatible,
            "modules_reset": not same_model and bool(old.modules),
            "old_mac": pv.display_mac(old.mac),
            "new_mac": pv.display_mac(body.mac),
            "number": ctx.db.get(Extension, old.extension_id).number if old.extension_id else None,
        }
    old.is_deleted, old.updated_by = True, ctx.user.id
    ctx.db.flush()  # releases registration capacity before assigning the replacement
    data.update(
        mac=body.mac,
        model_id=model.id,
        modules=modules,
        keys=[k for k in data["keys"] if k["position"] <= limit],
    )
    new = phones.save_device(ctx, phones.DeviceIn(**data), target)
    write_audit(
        ctx.db,
        "phone_replaced",
        user_id=ctx.user.id,
        object_type="device",
        object_id=old.id,
        details={"old_mac": old.mac, "new_mac": new.mac, "skipped_keys": len(incompatible)},
        ip=ctx.ip,
    )
    ctx.db.commit()
    return {"dry_run": False, "device": phones.device_views(ctx.db, [new])[0]}
