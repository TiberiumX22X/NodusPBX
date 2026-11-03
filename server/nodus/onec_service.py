"""Справочник из 1С: по OData (станция читает) или из файла CSV, загруженного в портале.

Адрес, пользователь 1С «только чтение», имя таблицы и соответствие полей вводятся в портале;
пароль хранится зашифрованным. Записи связываются по ключу 1С (ключ в `ldap_dn` с префиксом «1c:»).
Уволенным считается сотрудник с заполненной датой увольнения (или признаком «Истина»).
Остальная логика обновления общая с каталогом LDAP (`ldap_service.plan/apply`).
"""

from __future__ import annotations

import base64
import csv
import io
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from nodus import secrets_store
from nodus.ldap_service import LdapError
from nodus.settings_store import get_setting

SECRET_KEY = "onec.password"  # noqa: S105
MAX_ENTRIES = 20000
PAGE = 500

# подменяется в тестах: (url, user, password, verify) -> разобранный JSON
Http = Callable[[str, str, str, bool], dict[str, Any]]
_http: Http | None = None


def has_password(db: Session) -> bool:
    return secrets_store.has(db, SECRET_KEY)


def _get_json(url: str, user: str, password: str, verify: bool) -> dict[str, Any]:
    if _http is not None:
        return _http(url, user, password, verify)
    req = urllib.request.Request(  # noqa: S310 — адрес задаёт администратор
        url,
        headers={  # noqa: S310 — адрес задаёт администратор
            "Accept": "application/json",
            "Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode(),
        },
    )
    ctx = ssl.create_default_context()
    if not verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8-sig"))
    except urllib.error.HTTPError as e:
        hint = {
            401: "неверный логин или пароль",
            403: "нет прав на чтение",
            404: "таблица или адрес не найдены",
        }.get(e.code, f"код {e.code}")
        raise LdapError(f"1С ответила с ошибкой: {hint}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LdapError(f"Ошибка соединения с 1С: {getattr(e, 'reason', e)}") from e
    except ValueError as e:
        raise LdapError("1С вернула не JSON: проверьте адрес OData") from e
    if not isinstance(data, dict):
        raise LdapError("1С вернула неожиданный ответ")
    return data


def _is_dismissed(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v if v is not None else "").strip()
    if s.lower() in ("", "0", "false", "ложь", "нет") or s.startswith("0001-01-01"):
        return False
    return True  # любая другая дата или «истина» — сотрудник уволен


def _text(v: Any, n: int) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def _row(
    key: str,
    name: Any,
    position: Any,
    department: Any,
    phone: Any,
    mobile: Any,
    email: Any,
    dismissed: Any,
) -> dict[str, Any] | None:
    full = _text(name, 128)
    if not full or not key:
        return None
    return {"dn": f"1c:{key}"[:512], "full_name": full, "position": _text(position, 128),
            "department": _text(department, 128), "phone": _text(phone, 64),
            "mobile": _text(mobile, 64), "email": _text(email, 254),
            "dismissed": _is_dismissed(dismissed)}  # fmt: skip


def fetch(db: Session) -> list[dict[str, Any]]:
    url = str(get_setting(db, "onec.url")).strip().rstrip("/")
    if not url:
        raise LdapError("Не указан адрес OData 1С")
    password = secrets_store.get(db, SECRET_KEY)
    if not password:
        raise LdapError("Не задан пароль пользователя 1С")
    entity = str(get_setting(db, "onec.entity")).strip()
    if not entity:
        raise LdapError("Не указана таблица 1С")
    f = {
        k: str(get_setting(db, f"onec.f_{k}")).strip()
        for k in ("key", "name", "position", "department", "phone", "mobile", "email", "dismissed")
    }
    user = str(get_setting(db, "onec.user"))
    verify = bool(get_setting(db, "onec.verify_cert"))
    out: list[dict[str, Any]] = []
    skip = 0
    while len(out) < MAX_ENTRIES:
        q = urllib.parse.urlencode({"$format": "json", "$top": PAGE, "$skip": skip})
        data = _get_json(f"{url}/{urllib.parse.quote(entity)}?{q}", user, password, verify)
        items = data.get("value")
        if not isinstance(items, list):
            raise LdapError("В ответе 1С нет списка записей: проверьте имя таблицы")
        for it in items:
            if not isinstance(it, dict):
                continue
            r = _row(
                str(it.get(f["key"]) or ""),
                it.get(f["name"]),
                it.get(f["position"]),
                it.get(f["department"]),
                it.get(f["phone"]),
                it.get(f["mobile"]),
                it.get(f["email"]),
                it.get(f["dismissed"]),
            )
            if r:
                out.append(r)
        if len(items) < PAGE:
            break
        skip += PAGE
    return out


# имена столбцов файла: русские и английские
CSV_COLUMNS = {
    "key": ("код", "табельный номер", "ключ", "key", "id"),
    "name": ("фио", "сотрудник", "наименование", "full_name", "name"),
    "position": ("должность", "position"),
    "department": ("подразделение", "department"),
    "phone": ("телефон", "внутренний", "внутренний номер", "phone", "number"),
    "mobile": ("мобильный", "mobile"),
    "email": ("почта", "email", "e-mail", "электронная почта"),
    "dismissed": ("дата увольнения", "уволен", "dismissed"),
}


def parse_csv(text: str) -> list[dict[str, Any]]:
    """Файл CSV (разделитель «;» или «,»), первая строка — названия столбцов."""
    text = text.lstrip("﻿")
    if not text.strip():
        raise LdapError("Файл пуст")
    delim = ";" if text.splitlines()[0].count(";") >= text.splitlines()[0].count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    head = [h.strip().lower() for h in next(reader, [])]
    idx = {k: next((head.index(n) for n in names if n in head), -1)
           for k, names in CSV_COLUMNS.items()}  # fmt: skip
    if idx["name"] < 0:
        raise LdapError("В файле нет столбца «ФИО» в первой строке")
    out: list[dict[str, Any]] = []
    for line in reader:
        if len(out) >= MAX_ENTRIES:
            break
        if not any(c.strip() for c in line):
            continue

        def col(k: str, line: list[str] = line) -> str:
            return line[idx[k]].strip() if 0 <= idx[k] < len(line) else ""

        name = col("name")
        key = col("key") or name.casefold()
        r = _row(
            key,
            name,
            col("position"),
            col("department"),
            col("phone"),
            col("mobile"),
            col("email"),
            col("dismissed"),
        )
        if r:
            out.append(r)
    return out


def check(db: Session) -> dict[str, Any]:
    try:
        rows = fetch(db)
    except LdapError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": f"Подключение работает, найдено записей: {len(rows)}",
            "count": len(rows), "sample": rows[:5]}  # fmt: skip
