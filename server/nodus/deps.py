"""Зависимости FastAPI: БД, текущая сессия, проверка прав."""

from __future__ import annotations

import ipaddress
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session as DbSession
from starlette.requests import HTTPConnection

from nodus import auth_service as svc
from nodus import clock
from nodus.db import make_engine
from nodus.models import ApiToken, User
from nodus.models import Session as SessionRow
from nodus.security import token_hash

COOKIE_NAME = "nodus_session"

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine()
    return _engine


def get_db() -> Iterator[DbSession]:
    with DbSession(get_engine(), expire_on_commit=False) as db:
        yield db


@dataclass
class Ctx:
    db: DbSession
    session: SessionRow  # у запроса по токену API сессии нет (None), права ограничены токеном
    user: User
    ip: str | None
    token: ApiToken | None = None


def client_ip(request: HTTPConnection) -> str | None:
    return request.client.host if request.client else None


def _load(request: HTTPConnection, db: DbSession) -> tuple[SessionRow, User]:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(401, "Нужен вход")
    row = db.scalar(select(SessionRow).where(SessionRow.token_hash == token_hash(token)))
    if row is None or row.revoked_at is not None or row.expires_at <= clock.utcnow():
        raise HTTPException(401, "Нужен вход")
    user = db.get(User, row.user_id)
    if user is None or not user.is_active or svc.is_locked(user):
        raise HTTPException(401, "Нужен вход")
    return row, user


def any_stage(request: Request, db: DbSession = Depends(get_db)) -> Ctx:
    """Сессия после пароля, второй фактор может быть ещё не пройден."""
    row, user = _load(request, db)
    return Ctx(db, row, user, client_ip(request))


def mfa_done(ctx: Ctx = Depends(any_stage)) -> Ctx:
    if ctx.session.mfa_verified_at is None and svc.totp_required(ctx.db, ctx.user):
        raise HTTPException(401, "Нужен второй фактор")
    return ctx


def full_access(ctx: Ctx = Depends(mfa_done)) -> Ctx:
    if svc.password_expired(ctx.db, ctx.user):
        raise HTTPException(403, "password_change_required")
    return ctx


def bearer(conn: HTTPConnection) -> str | None:
    h = conn.headers.get("authorization", "")
    return h[7:].strip() if h[:7].lower() == "bearer " else None


def _from_token(conn: HTTPConnection, db: DbSession, raw: str) -> tuple[Ctx, set[str]]:
    bad = HTTPException(401, "Неверный или просроченный токен")
    tok = db.scalar(select(ApiToken).where(ApiToken.token_hash == token_hash(raw)))
    now = clock.utcnow()
    if tok is None or tok.revoked_at is not None or (tok.expires_at and tok.expires_at <= now):
        raise bad
    ip = client_ip(conn)
    if tok.networks:
        try:
            addr = ipaddress.ip_address(ip or "")
            ok = any(addr in ipaddress.ip_network(n, strict=False) for n in tok.networks)
        except ValueError:
            ok = False
        if not ok:
            raise bad
    user = db.get(User, tok.owner_id)
    if user is None or not user.is_active or svc.is_locked(user):
        raise bad
    if tok.last_used_at is None or tok.last_used_at < now - timedelta(minutes=1):
        tok.last_used_at, tok.last_used_ip = now, (ip or "")[:64]
        db.commit()
    # права токена не шире прав его владельца: если у владельца отняли право, токен его теряет
    perms = set(tok.permissions) & set(svc.permission_codes(db, user))
    return Ctx(db, None, user, ip, tok), perms  # type: ignore[arg-type]


def resolve(conn: HTTPConnection, db: DbSession) -> tuple[Ctx, set[str]]:
    """Кто обращается и какие у него права: токен API (Authorization: Bearer) или сессия."""
    raw = bearer(conn)
    if raw:
        return _from_token(conn, db, raw)
    row, user = _load(conn, db)
    ctx = Ctx(db, row, user, client_ip(conn))
    if row.mfa_verified_at is None and svc.totp_required(db, user):
        raise HTTPException(401, "Нужен второй фактор")
    if svc.password_expired(db, user):
        raise HTTPException(403, "password_change_required")
    return ctx, set(svc.permission_codes(db, user))


def require_permission(code: str) -> Callable[..., Ctx]:
    def dep(request: Request, db: DbSession = Depends(get_db)) -> Ctx:
        ctx, perms = resolve(request, db)
        if code not in perms:
            raise HTTPException(403, "Недостаточно прав")
        return ctx

    return dep


def require_any(*codes: str) -> Callable[..., Ctx]:
    """Доступ, если есть хотя бы одно из прав."""

    def dep(request: Request, db: DbSession = Depends(get_db)) -> Ctx:
        ctx, perms = resolve(request, db)
        if not perms & set(codes):
            raise HTTPException(403, "Недостаточно прав")
        return ctx

    return dep
