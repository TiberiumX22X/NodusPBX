"""Вход в портал: пароль, второй фактор, выход, смена пароля."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session as DbSession

from nodus import auth_service as svc
from nodus import clock, throttle
from nodus.audit import write_audit
from nodus.deps import COOKIE_NAME, Ctx, any_stage, client_ip, get_db, mfa_done
from nodus.models import Session as SessionRow
from nodus.models import UserTotp
from nodus.security import (
    DUMMY_HASH,
    decrypt,
    encrypt,
    hash_password,
    match_totp_step,
    new_token,
    new_totp_secret,
    token_hash,
    totp_uri,
    verify_password,
)
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/auth", tags=["auth"])

BAD_LOGIN = "Неверный логин или пароль"
BAD_CODE = "Неверный код"


class LoginIn(BaseModel):
    login: str
    password: str


class CodeIn(BaseModel):
    code: str


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


class RecoverPasswordIn(BaseModel):
    login: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=1, max_length=1024)


@router.post("/recover-password")
def recover_password(body: RecoverPasswordIn, request: Request, response: Response,
                     db: DbSession = Depends(get_db)) -> dict[str, str]:
    from nodus import password_recovery as recovery

    response.headers["Cache-Control"] = "no-store"
    ip = client_ip(request)
    key = f"recovery:{ip}"
    if throttle.blocked(key):
        raise HTTPException(429, "Слишком много попыток, подождите 10 минут")
    try:
        recovery.recover(db, body.login, body.code, body.new_password, ip)
    except recovery.RecoveryError as e:
        throttle.fail(key)
        write_audit(db, "password_recovery_failed", ip=ip)
        db.commit()
        raise HTTPException(400, str(e)) from e
    except svc.PolicyError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"status": "ok"}


def stage(db: DbSession, ctx: Ctx) -> str:
    if ctx.session.mfa_verified_at is None and svc.totp_required(db, ctx.user):
        return "mfa_required" if svc.has_confirmed_totp(db, ctx.user.id) else "mfa_enroll_required"
    return "ok"


@router.post("/login")
def login(
    body: LoginIn, request: Request, response: Response, db: DbSession = Depends(get_db)
) -> dict[str, Any]:
    ip = client_ip(request)
    if throttle.blocked(ip):
        write_audit(db, "login_throttled", ip=ip)
        db.commit()
        raise HTTPException(
            429, "Слишком много неудачных входов с этого адреса, подождите 10 минут"
        )
    user = svc.find_user(db, body.login)
    if user is None:
        throttle.fail(ip)
        verify_password(DUMMY_HASH, body.password)  # выровнять время ответа
        write_audit(db, "login_failed", details={"reason": "unknown_login"}, ip=ip)
        db.commit()
        raise HTTPException(401, BAD_LOGIN)

    password_ok = verify_password(user.password_hash, body.password)
    if not user.is_active or svc.is_locked(user):
        throttle.fail(ip)
        write_audit(
            db, "login_failed", user_id=user.id, details={"reason": "locked_or_inactive"}, ip=ip
        )
        db.commit()
        raise HTTPException(401, BAD_LOGIN)
    if not password_ok:
        throttle.fail(ip)
        locked = svc.register_failure(db, user)
        write_audit(db, "login_failed", user_id=user.id, details={"reason": "bad_password"}, ip=ip)
        if locked:
            write_audit(db, "account_locked", user_id=user.id, ip=ip)
        db.commit()
        raise HTTPException(401, BAD_LOGIN)

    svc.register_success(user)
    token = new_token()
    ttl = int(get_setting(db, "auth.session_ttl_minutes"))
    row = SessionRow(
        user_id=user.id,
        token_hash=token_hash(token),
        expires_at=clock.utcnow() + timedelta(minutes=ttl),
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )
    db.add(row)
    write_audit(db, "login_password_ok", user_id=user.id, ip=ip)
    db.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        samesite="strict",
        secure=bool(get_setting(db, "auth.cookie_secure")),
        max_age=ttl * 60,
        path="/",
    )
    ctx = Ctx(db, row, user, ip)
    return {"status": stage(db, ctx), "password_change_required": svc.password_expired(db, user)}


@router.get("/me")
def me(ctx: Ctx = Depends(any_stage)) -> dict[str, Any]:
    db, user = ctx.db, ctx.user
    st = stage(db, ctx)
    if st != "ok":
        return {"status": st, "can_skip": bool(get_setting(db, "auth.totp_allow_skip"))}
    return {
        "status": "ok",
        "password_change_required": svc.password_expired(db, user),
        "user": {
            "id": user.id,
            "login": user.login,
            "full_name": user.full_name,
            "role": svc.role_name(db, user),
        },
        "permissions": svc.permission_codes(db, user),
        "timezone": get_setting(db, "station.timezone"),
        "idle_timeout_minutes": int(get_setting(db, "auth.idle_timeout_minutes")),
    }


@router.post("/logout")
def logout(response: Response, ctx: Ctx = Depends(any_stage)) -> dict[str, str]:
    ctx.session.revoked_at = clock.utcnow()
    write_audit(ctx.db, "logout", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.post("/totp/enroll")
def totp_enroll(ctx: Ctx = Depends(any_stage)) -> dict[str, str]:
    db, user = ctx.db, ctx.user
    if not svc.totp_required(db, user):
        raise HTTPException(403, "Второй фактор для этой роли не используется")
    if svc.has_confirmed_totp(db, user.id):
        raise HTTPException(409, "Второй фактор уже настроен")
    secret = new_totp_secret()
    row = svc.get_totp(db, user.id)
    if row is None:
        db.add(UserTotp(user_id=user.id, secret_encrypted=encrypt(secret)))
    else:
        row.secret_encrypted = encrypt(secret)
    db.commit()
    issuer = str(get_setting(db, "auth.totp_issuer"))
    return {"secret": secret, "uri": totp_uri(secret, user.login, issuer)}


def _check_code(ctx: Ctx, code: str, *, confirming: bool) -> UserTotp:
    db, user = ctx.db, ctx.user
    row = svc.get_totp(db, user.id)
    if row is None or (row.confirmed_at is not None) == confirming:
        text = "Сначала настройте второй фактор" if confirming else "Нет второго фактора"
        raise HTTPException(409, text)
    secret = decrypt(row.secret_encrypted)
    step = match_totp_step(secret, code, clock.utcnow().timestamp(), row.last_used_step)
    if step is None:
        locked = svc.register_failure(db, user)
        write_audit(db, "totp_failed", user_id=user.id, ip=ctx.ip)
        if locked:
            write_audit(db, "account_locked", user_id=user.id, ip=ctx.ip)
        db.commit()
        raise HTTPException(401, BAD_CODE)
    row.last_used_step = step
    return row


@router.post("/totp/confirm")
def totp_confirm(body: CodeIn, ctx: Ctx = Depends(any_stage)) -> dict[str, str]:
    row = _check_code(ctx, body.code, confirming=True)
    now = clock.utcnow()
    row.confirmed_at = now
    ctx.session.mfa_verified_at = now
    write_audit(ctx.db, "totp_enrolled", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return {"status": "ok"}


@router.post("/totp/skip")
def totp_skip(ctx: Ctx = Depends(any_stage)) -> dict[str, str]:
    """Войти без второго фактора, если станция это разрешает и он ещё не подключён."""
    db, user = ctx.db, ctx.user
    if not svc.totp_required(db, user):
        raise HTTPException(403, "Второй фактор для этой роли не используется")
    if not get_setting(db, "auth.totp_allow_skip"):
        raise HTTPException(403, "Пропуск второго фактора запрещён настройками станции")
    if svc.has_confirmed_totp(db, user.id):
        raise HTTPException(409, "Второй фактор уже подключён, введите код")
    ctx.session.mfa_verified_at = clock.utcnow()
    write_audit(db, "totp_skipped", user_id=user.id, ip=ctx.ip)
    db.commit()
    return {"status": "ok"}


@router.get("/totp/status")
def totp_status(ctx: Ctx = Depends(mfa_done)) -> dict[str, bool]:
    db, user = ctx.db, ctx.user
    return {
        "applies": svc.totp_required(db, user),
        "enabled": svc.has_confirmed_totp(db, user.id),
        "can_disable": bool(get_setting(db, "auth.totp_allow_skip")),
    }


class PasswordIn(BaseModel):
    password: str


@router.post("/totp/disable")
def totp_disable(body: PasswordIn, ctx: Ctx = Depends(mfa_done)) -> dict[str, str]:
    db, user = ctx.db, ctx.user
    if not get_setting(db, "auth.totp_allow_skip"):
        raise HTTPException(403, "Отключать второй фактор запрещено настройками станции")
    if not verify_password(user.password_hash, body.password):
        svc.register_failure(db, user)
        write_audit(db, "totp_disable_failed", user_id=user.id, ip=ctx.ip)
        db.commit()
        raise HTTPException(401, "Неверный пароль")
    row = svc.get_totp(db, user.id)
    if row is not None:
        db.delete(row)
    write_audit(db, "totp_disabled", user_id=user.id, ip=ctx.ip)
    db.commit()
    return {"status": "ok"}


@router.post("/totp/verify")
def totp_verify(body: CodeIn, ctx: Ctx = Depends(any_stage)) -> dict[str, Any]:
    _check_code(ctx, body.code, confirming=False)
    ctx.session.mfa_verified_at = clock.utcnow()
    write_audit(ctx.db, "login_ok", user_id=ctx.user.id, ip=ctx.ip)
    ctx.db.commit()
    return {"status": "ok", "password_change_required": svc.password_expired(ctx.db, ctx.user)}


@router.post("/change-password")
def change_password(body: ChangePasswordIn, ctx: Ctx = Depends(mfa_done)) -> dict[str, str]:
    db, user = ctx.db, ctx.user
    if not verify_password(user.password_hash, body.old_password):
        svc.register_failure(db, user)
        write_audit(db, "password_change_failed", user_id=user.id, ip=ctx.ip)
        db.commit()
        raise HTTPException(401, "Неверный текущий пароль")
    try:
        svc.check_password_policy(db, body.new_password, user.login, user.password_hash)
    except svc.PolicyError as e:
        raise HTTPException(422, str(e)) from e
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = clock.utcnow()
    user.must_change_password = False
    svc.revoke_sessions(db, user.id, except_id=ctx.session.id)
    write_audit(db, "password_changed", user_id=user.id, ip=ctx.ip)
    db.commit()
    return {"status": "ok"}
