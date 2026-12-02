"""Управление пользователями, ролями и правами (право users.manage)."""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from nodus import auth_service as svc
from nodus import clock
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Permission, Role, RolePermission, User, UserTotp
from nodus.models import Session as SessionRow
from nodus.security import hash_password

router = APIRouter(prefix="/api", tags=["users"])
manage = require_permission("users.manage")

LOGIN_RE = re.compile(r"^[A-Za-z0-9._-]{3,64}$")


class UserCreate(BaseModel):
    login: str
    full_name: str | None = None
    role_id: int
    password: str

    @field_validator("login")
    @classmethod
    def _login(cls, v: str) -> str:
        if not LOGIN_RE.match(v):
            raise ValueError("Логин: 3–64 символа, латиница, цифры, точка, дефис, подчёркивание")
        return v


class UserPatch(BaseModel):
    full_name: str | None = None
    role_id: int | None = None
    is_active: bool | None = None


class PasswordIn(BaseModel):
    password: str


class PermissionsIn(BaseModel):
    codes: list[str]


def _view(ctx: Ctx, u: User) -> dict[str, Any]:
    last = ctx.db.scalar(select(func.max(SessionRow.created_at)).where(SessionRow.user_id == u.id))
    return {
        "last_login": last.isoformat() if last else None,
        "id": u.id,
        "login": u.login,
        "full_name": u.full_name,
        "role_id": u.role_id,
        "role": svc.role_name(ctx.db, u),
        "is_active": u.is_active,
        "locked": svc.is_locked(u),
        "has_totp": svc.has_confirmed_totp(ctx.db, u.id),
        "must_change_password": u.must_change_password,
    }


def _get(ctx: Ctx, user_id: int) -> User:
    u = ctx.db.get(User, user_id)
    if u is None or u.is_deleted:
        raise HTTPException(404, "Пользователь не найден")
    return u


def _other_active_admins(ctx: Ctx, target: User) -> int:
    admin_id = ctx.db.scalar(select(Role.id).where(Role.name == "administrator"))
    return ctx.db.scalar(
        select(func.count())
        .select_from(User)
        .where(User.role_id == admin_id, User.is_active.is_(True), User.id != target.id)
    )


@router.get("/users")
def list_users(ctx: Ctx = Depends(manage)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(User).where(User.is_deleted.is_(False)).order_by(User.login))
    return [_view(ctx, u) for u in rows]


@router.post("/users", status_code=201)
def create_user(body: UserCreate, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    db = ctx.db
    if db.get(Role, body.role_id) is None:
        raise HTTPException(422, "Нет такой роли")
    try:
        svc.check_password_policy(db, body.password, body.login)
    except svc.PolicyError as e:
        raise HTTPException(422, str(e)) from e
    user = User(
        login=body.login,
        full_name=body.full_name,
        role_id=body.role_id,
        password_hash=hash_password(body.password),
        must_change_password=True,  # первый пароль выдан администратором
        updated_by=ctx.user.id,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        raise HTTPException(409, "Такой логин уже есть") from e
    write_audit(db, "user_created", user_id=ctx.user.id, object_type="user",
                object_id=user.id, details={"login": user.login, "role_id": user.role_id},
                ip=ctx.ip)  # fmt: skip
    db.commit()
    return _view(ctx, user)


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    db, user = ctx.db, _get(ctx, user_id)
    admin_role = db.scalar(select(Role.id).where(Role.name == "administrator"))
    changes: dict[str, Any] = {}
    if body.role_id is not None and body.role_id != user.role_id:
        if db.get(Role, body.role_id) is None:
            raise HTTPException(422, "Нет такой роли")
        if user.role_id == admin_role and _other_active_admins(ctx, user) == 0:
            raise HTTPException(409, "Нельзя убрать роль у последнего администратора")
        changes["role_id"] = [user.role_id, body.role_id]
        user.role_id = body.role_id
        svc.revoke_sessions(db, user.id)
    if body.is_active is not None and body.is_active != user.is_active:
        if not body.is_active:
            if user.id == ctx.user.id:
                raise HTTPException(409, "Нельзя отключить самого себя")
            if user.role_id == admin_role and _other_active_admins(ctx, user) == 0:
                raise HTTPException(409, "Нельзя отключить последнего администратора")
            svc.revoke_sessions(db, user.id)
        changes["is_active"] = body.is_active
        user.is_active = body.is_active
    if body.full_name is not None and body.full_name != user.full_name:
        changes["full_name"] = True
        user.full_name = body.full_name
    user.updated_by = ctx.user.id
    write_audit(db, "user_changed", user_id=ctx.user.id, object_type="user",
                object_id=user.id, details=changes, ip=ctx.ip)  # fmt: skip
    db.commit()
    return _view(ctx, user)


@router.delete("/users/{user_id}")
def delete_user(user_id: int, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    """Мягкое удаление: вход закрыт, сеансы закрыты, логин освобождается, журнал остаётся."""
    db, user = ctx.db, _get(ctx, user_id)
    if user.id == ctx.user.id:
        raise HTTPException(409, "Нельзя удалить самого себя")
    admin_role = db.scalar(select(Role.id).where(Role.name == "administrator"))
    if user.role_id == admin_role and _other_active_admins(ctx, user) == 0:
        raise HTTPException(409, "Нельзя удалить последнего администратора")
    login = user.login
    svc.revoke_sessions(db, user.id)
    db.execute(delete(UserTotp).where(UserTotp.user_id == user.id))
    user.is_active = False
    user.is_deleted = True
    user.login = f"{login[:40]}~удалён-{user.id}"
    user.updated_by = ctx.user.id
    write_audit(db, "user_deleted", user_id=ctx.user.id, object_type="user",
                object_id=user.id, details={"login": login}, ip=ctx.ip)  # fmt: skip
    db.commit()
    return {"status": "deleted"}


@router.post("/users/{user_id}/recovery-code")
def recovery_code(user_id: int, response: Response,
                  ctx: Ctx = Depends(manage)) -> dict[str, str]:
    from nodus import password_recovery as recovery

    try:
        result = recovery.issue(ctx.db, user_id, actor_id=ctx.user.id, ip=ctx.ip)
    except recovery.RecoveryError as e:
        raise HTTPException(422, str(e)) from e
    ctx.db.commit()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, body: PasswordIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    db, user = ctx.db, _get(ctx, user_id)
    try:
        svc.check_password_policy(db, body.password, user.login)
    except svc.PolicyError as e:
        raise HTTPException(422, str(e)) from e
    user.password_hash = hash_password(body.password)
    user.password_changed_at = clock.utcnow()
    user.must_change_password = True
    svc.register_success(user)
    svc.revoke_sessions(db, user.id)
    write_audit(db, "password_reset", user_id=ctx.user.id, object_type="user",
                object_id=user.id, ip=ctx.ip)  # fmt: skip
    db.commit()
    return _view(ctx, user)


@router.post("/users/{user_id}/unlock")
def unlock(user_id: int, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    user = _get(ctx, user_id)
    svc.register_success(user)
    write_audit(ctx.db, "user_unlocked", user_id=ctx.user.id, object_type="user",
                object_id=user.id, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _view(ctx, user)


@router.post("/users/{user_id}/reset-totp")
def reset_totp(user_id: int, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Сбросить второй фактор (потерян телефон): при следующем входе настраивается заново."""
    db, user = ctx.db, _get(ctx, user_id)
    db.execute(delete(UserTotp).where(UserTotp.user_id == user.id))
    svc.revoke_sessions(db, user.id)
    write_audit(db, "totp_reset", user_id=ctx.user.id, object_type="user",
                object_id=user.id, ip=ctx.ip)  # fmt: skip
    db.commit()
    return _view(ctx, user)


@router.get("/permissions")
def list_permissions(ctx: Ctx = Depends(manage)) -> list[dict[str, Any]]:
    rows = ctx.db.scalars(select(Permission).order_by(Permission.code))
    return [{"code": p.code, "description": p.description} for p in rows]


@router.get("/roles")
def list_roles(ctx: Ctx = Depends(manage)) -> list[dict[str, Any]]:
    out = []
    for r in ctx.db.scalars(select(Role).order_by(Role.id)):
        codes = ctx.db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == r.id)
            .order_by(Permission.code)
        )
        out.append({"id": r.id, "name": r.name, "description": r.description,
                    "is_system": r.is_system, "permissions": list(codes)})  # fmt: skip
    return out


@router.put("/roles/{role_id}/permissions")
def set_role_permissions(
    role_id: int, body: PermissionsIn, ctx: Ctx = Depends(manage)
) -> dict[str, Any]:
    db = ctx.db
    role = db.get(Role, role_id)
    if role is None:
        raise HTTPException(404, "Роль не найдена")
    if role.name == "administrator":
        raise HTTPException(409, "У администратора всегда все права")
    wanted = set(body.codes)
    perms = {p.code: p.id for p in db.scalars(select(Permission))}
    unknown = wanted - perms.keys()
    if unknown:
        raise HTTPException(422, f"Неизвестные права: {', '.join(sorted(unknown))}")
    db.execute(delete(RolePermission).where(RolePermission.role_id == role_id))
    for code in sorted(wanted):
        db.add(RolePermission(role_id=role_id, permission_id=perms[code]))
    write_audit(db, "role_permissions_changed", user_id=ctx.user.id, object_type="role",
                object_id=role_id, details={"codes": sorted(wanted)}, ip=ctx.ip)  # fmt: skip
    db.commit()
    return {"id": role_id, "permissions": sorted(wanted)}
