"""Пакет подключения второго узла: параметры пары и ключи главного узла, зашифрованные фразой.

Пакет скачивается на главном узле и загружается на втором. Без фразы он бесполезен; ключи
шифрования и пароли ролей на узлах обязаны совпадать, поэтому переносятся вместе с параметрами.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

MAGIC = b"NODUSJOIN1"
MIN_PHRASE = 8


class PackageError(Exception):
    pass


def _key(phrase: str, salt: bytes) -> bytes:
    raw = hashlib.scrypt(phrase.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return base64.urlsafe_b64encode(raw)


def seal(data: dict[str, Any], phrase: str) -> bytes:
    if len(phrase) < MIN_PHRASE:
        raise PackageError(f"Фраза короче {MIN_PHRASE} символов")
    salt = os.urandom(16)
    token = Fernet(_key(phrase, salt)).encrypt(json.dumps(data).encode())
    return MAGIC + salt + token


def open_(blob: bytes, phrase: str) -> dict[str, Any]:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 17:
        raise PackageError("Это не пакет подключения NodusPBX")
    salt = blob[len(MAGIC) : len(MAGIC) + 16]
    try:
        raw = Fernet(_key(phrase, salt)).decrypt(blob[len(MAGIC) + 16 :])
        d = json.loads(raw)
    except (InvalidToken, ValueError) as e:
        raise PackageError("Неверная фраза или повреждённый пакет") from e
    if not isinstance(d, dict):
        raise PackageError("Повреждённый пакет")
    return d
