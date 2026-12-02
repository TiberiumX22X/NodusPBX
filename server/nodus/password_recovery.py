"""Восстановление по коду администратора: одноразово, 15 минут, без обхода 2FA."""

from datetime import timedelta
from secrets import compare_digest

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import auth_service as auth
from nodus import clock
from nodus.audit import write_audit
from nodus.models import PasswordRecovery, User
from nodus.security import hash_password, new_token, token_hash

BAD_CODE = "Неверный или недействительный код восстановления"


class RecoveryError(ValueError):
    pass


def issue(db: Session, user_id: int, *, actor_id: int | None = None,
          ip: str | None = None) -> dict[str, str]:
    user = db.scalar(select(User).where(User.id == user_id).with_for_update()
                     .execution_options(populate_existing=True))
    if not user or user.is_deleted or not user.is_active:
        raise RecoveryError("Нужна действующая учётная запись")
    token = new_token()
    row = db.get(PasswordRecovery, user.id, populate_existing=True)
    if row is None:
        row = PasswordRecovery(user_id=user.id)
        db.add(row)
    row.token_hash = token_hash(token)
    row.password_fingerprint = token_hash(user.password_hash)
    row.expires_at = clock.utcnow() + timedelta(minutes=15)
    row.used_at = None
    write_audit(db, "password_recovery_issued", user_id=actor_id, object_type="user",
                object_id=user.id, details={"login": user.login}, ip=ip)
    return {"code": token, "expires_at": row.expires_at.isoformat(), "login": user.login}


def recover(db: Session, login: str, code: str, password: str, ip: str | None) -> None:
    user = auth.find_user(db, login)
    if user is None:
        raise RecoveryError(BAD_CODE)
    user = db.scalar(select(User).where(User.id == user.id).with_for_update()
                     .execution_options(populate_existing=True))
    row = db.get(PasswordRecovery, user.id, populate_existing=True)
    if (not user.is_active or user.is_deleted or row is None or row.used_at is not None
            or row.expires_at <= clock.utcnow()
            or not compare_digest(row.token_hash, token_hash(code.strip()))
            or not compare_digest(row.password_fingerprint, token_hash(user.password_hash))):
        raise RecoveryError(BAD_CODE)
    auth.check_password_policy(db, password, user.login, user.password_hash)
    user.password_hash = hash_password(password)
    user.password_changed_at = clock.utcnow()
    user.must_change_password = False
    auth.register_success(user)
    row.used_at = clock.utcnow()
    auth.revoke_sessions(db, user.id)
    write_audit(db, "password_recovered", user_id=user.id, object_type="user",
                object_id=user.id, ip=ip)
