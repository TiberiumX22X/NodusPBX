import pyotp
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus.models import Role, User, UserTotp
from nodus.security import encrypt, hash_password

PASSWORD = "Correct-Horse-42"


def make_user(engine, login, role="operator", password=PASSWORD, *, totp=False, **extra):
    """Создать пользователя напрямую в БД. Возвращает (id, секрет TOTP или None)."""
    with Session(engine) as db:
        role_id = db.scalar(sa.select(Role.id).where(Role.name == role))
        u = User(login=login, role_id=role_id, password_hash=hash_password(password), **extra)
        db.add(u)
        db.flush()
        secret = None
        if totp:
            secret = pyotp.random_base32()
            db.add(UserTotp(user_id=u.id, secret_encrypted=encrypt(secret),
                            confirmed_at=u.password_changed_at or None))  # fmt: skip
            db.flush()
            db.execute(sa.text("UPDATE user_totp SET confirmed_at = now()"))
        db.commit()
        return u.id, secret


def code_at(secret, clock):
    return pyotp.TOTP(secret).at(clock.now)


def login(client, login_name, password=PASSWORD):
    return client.post("/api/auth/login", json={"login": login_name, "password": password})


def login_admin(client, clock, login_name, secret):
    """Полный вход администратора: пароль и код. Двигает часы, чтобы код был новым."""
    clock.advance(31)
    r = login(client, login_name)
    assert r.status_code == 200 and r.json()["status"] == "mfa_required", r.text
    r = client.post("/api/auth/totp/verify", json={"code": code_at(secret, clock)})
    assert r.status_code == 200, r.text
    return r
