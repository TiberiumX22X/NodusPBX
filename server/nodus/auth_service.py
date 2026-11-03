"""Логика входа: политика паролей, блокировки, сессии, второй фактор."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as DbSession

from nodus import clock, events_service
from nodus.models import Permission, Role, RolePermission, User, UserTotp
from nodus.models import Session as SessionRow
from nodus.security import verify_password
from nodus.settings_store import get_setting


class PolicyError(ValueError):
    pass


def check_password_policy(
    db: DbSession, password: str, login: str, old_hash: str | None = None
) -> None:
    """Проверка нового пароля по настройкам. Бросает PolicyError с текстом для человека."""
    min_len = int(get_setting(db, "auth.password_min_length"))
    if len(password) < min_len:
        raise PolicyError(f"Пароль короче {min_len} символов")
    if login.lower() in password.lower():
        raise PolicyError("Пароль не должен содержать логин")
    if len(set(password)) < 5:
        raise PolicyError("Пароль слишком однообразный")
    if old_hash and verify_password(old_hash, password):
        raise PolicyError("Новый пароль должен отличаться от прежнего")


def find_user(db: DbSession, login: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.login) == login.strip().lower()))


def is_locked(user: User) -> bool:
    return user.locked_until is not None and user.locked_until > clock.utcnow()


def register_failure(db: DbSession, user: User) -> bool:
    """Учесть неудачную попытку. Возвращает True, если пользователь только что заблокирован."""
    user.failed_attempts += 1
    if user.failed_attempts >= int(get_setting(db, "auth.max_failed_attempts")):
        minutes = int(get_setting(db, "auth.lockout_minutes"))
        user.locked_until = clock.utcnow() + timedelta(minutes=minutes)
        user.failed_attempts = 0
        revoke_sessions(db, user.id)
        events_service.emit(
            db,
            "auth",
            "account_locked",
            f"Учётная запись {user.login} заблокирована на {minutes} мин. "
            "после неудачных попыток входа",
            level="warning",
            dedupe_key=user.login,
            details={"login": user.login, "minutes": minutes},
        )
        return True
    return False


def register_success(user: User) -> None:
    user.failed_attempts = 0
    user.locked_until = None


def revoke_sessions(db: DbSession, user_id: int, except_id: int | None = None) -> None:
    stmt = (
        update(SessionRow)
        .where(SessionRow.user_id == user_id, SessionRow.revoked_at.is_(None))
        .values(revoked_at=clock.utcnow())
    )
    if except_id is not None:
        stmt = stmt.where(SessionRow.id != except_id)
    db.execute(stmt)


def role_name(db: DbSession, user: User) -> str:
    return db.scalar(select(Role.name).where(Role.id == user.role_id))


def totp_required(db: DbSession, user: User) -> bool:
    return role_name(db, user) in get_setting(db, "auth.totp_required_roles")


def get_totp(db: DbSession, user_id: int) -> UserTotp | None:
    return db.scalar(select(UserTotp).where(UserTotp.user_id == user_id))


def has_confirmed_totp(db: DbSession, user_id: int) -> bool:
    t = get_totp(db, user_id)
    return t is not None and t.confirmed_at is not None


def permission_codes(db: DbSession, user: User) -> list[str]:
    rows = db.scalars(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == user.role_id)
        .order_by(Permission.code)
    )
    return list(rows)


def password_expired(db: DbSession, user: User) -> bool:
    if user.must_change_password:
        return True
    max_age = int(get_setting(db, "auth.password_max_age_days"))
    if max_age <= 0:
        return False
    return clock.utcnow() - user.password_changed_at > timedelta(days=max_age)
