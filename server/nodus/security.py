"""Пароли (argon2id), токены сессий, шифрование секретов, одноразовые коды TOTP."""

from __future__ import annotations

import hashlib
import os
import secrets
from typing import Any

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet

_hasher = PasswordHasher()
# хэш для выравнивания времени ответа, когда логина не существует
DUMMY_HASH = _hasher.hash("nodus-dummy-password")

TOTP_PERIOD = 30


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _fernet() -> Fernet:
    key = os.environ.get("NODUS_SECRET_KEY")
    if not key:
        raise RuntimeError(
            "Не задана переменная окружения NODUS_SECRET_KEY "
            "(создать: python -c 'from cryptography.fernet import Fernet; "
            "print(Fernet.generate_key().decode())')"
        )
    return Fernet(key.encode())


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, login: str, issuer: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=login, issuer_name=issuer)


def match_totp_step(
    secret: str, code: str, now_ts: float, last_used_step: int | None
) -> int | None:
    """Номер шага, на котором код верен (допуск ±1 шаг), или None.

    Шаг не больше уже использованного отвергается: один код нельзя применить дважды.
    """
    code = (code or "").strip()
    if not (code.isdigit() and len(code) == 6):
        return None
    totp = pyotp.TOTP(secret, interval=TOTP_PERIOD)
    current = int(now_ts // TOTP_PERIOD)
    found: int | None = None
    for step in (current - 1, current, current + 1):
        if secrets.compare_digest(totp.generate_otp(step), code):
            found = step
    if found is None or (last_used_step is not None and found <= last_used_step):
        return None
    return found


def public(obj: Any, *fields: str) -> dict[str, Any]:
    return {f: getattr(obj, f) for f in fields}
