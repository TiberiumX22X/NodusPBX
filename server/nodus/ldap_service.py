"""Справочник сотрудников из каталога LDAP / Active Directory.

Все параметры вводятся в портале: адрес, защита соединения, учётная запись только для чтения
(пароль хранится зашифрованным в station_secrets), ветка, фильтр и атрибуты. Сначала «Проверить»,
затем «Предпросмотр» (что будет добавлено, обновлено, убрано) и «Обновить справочник». Станция
каталог только читает. В справочник попадают ФИО, должность, подразделение, внутренний номер и
мобильный; поля «Виден на телефонах» и «Замещающий» не затрагиваются.
"""

from __future__ import annotations

import re
import ssl
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from ldap3 import ALL, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock, secrets_store
from nodus.models import DirectoryEntry, Extension
from nodus.settings_store import get_setting

SECRET_KEY = "ldap.bind_password"  # noqa: S105
MAX_ENTRIES = 20000
MOBILE_OK = re.compile(r"^[0-9+()\- ]{3,32}$")

# подменяется в тестах: возвращает уже подключённое соединение
ConnectionFactory = Callable[[Session], Connection]
_factory: ConnectionFactory | None = None


class LdapError(Exception):
    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def _cfg(db: Session) -> dict[str, Any]:
    keys = (
        "host", "port", "security", "verify_cert", "bind_dn", "base_dn", "filter",
        "attr_name", "attr_position", "attr_department", "attr_phone", "attr_mobile", "attr_email",
    )  # fmt: skip
    return {k: get_setting(db, f"ldap.{k}") for k in keys}


def has_password(db: Session) -> bool:
    return secrets_store.has(db, SECRET_KEY)


def connect(db: Session) -> Connection:
    if _factory is not None:
        return _factory(db)
    c = _cfg(db)
    if not str(c["host"]).strip():
        raise LdapError("Не указан адрес сервера каталога")
    if not str(c["bind_dn"]).strip():
        raise LdapError("Не указана учётная запись для чтения каталога")
    password = secrets_store.get(db, SECRET_KEY)
    if not password:
        raise LdapError("Не задан пароль учётной записи")
    mode = str(c["security"])
    tls = Tls(validate=ssl.CERT_REQUIRED if c["verify_cert"] else ssl.CERT_NONE) \
        if mode != "none" else None  # fmt: skip
    server = Server(str(c["host"]).strip(), port=int(c["port"]), use_ssl=mode == "ldaps",
                    tls=tls, get_info=ALL, connect_timeout=10)  # fmt: skip
    conn = Connection(server, user=str(c["bind_dn"]).strip(), password=password,
                      receive_timeout=30, raise_exceptions=False)  # fmt: skip
    try:
        if not conn.open():
            raise LdapError("Сервер каталога не отвечает")
        if mode == "starttls" and not conn.start_tls():
            raise LdapError("Не удалось включить защиту StartTLS (проверьте сертификат сервера)")
        if not conn.bind():
            raise LdapError("Каталог не принял учётную запись или пароль")
    except LDAPException as e:
        raise LdapError(f"Ошибка соединения с каталогом: {e}") from e
    return conn


def _first(value: Any) -> str | None:
    if isinstance(value, list | tuple):
        value = value[0] if value else None
    s = str(value).strip() if value not in (None, "") else ""
    return s or None


def fetch(db: Session) -> list[dict[str, Any]]:
    c = _cfg(db)
    conn = connect(db)
    if not str(c["base_dn"]).strip():
        conn.unbind()
        raise LdapError("Не указана ветка каталога (Base DN)")
    attr_keys = (
        "attr_name",
        "attr_position",
        "attr_department",
        "attr_phone",
        "attr_mobile",
        "attr_email",
    )
    attrs = [str(c[k]).strip() for k in attr_keys if str(c[k]).strip()]
    for extra in ("cn", "userAccountControl"):
        if extra not in attrs:
            attrs.append(extra)
    out: list[dict[str, Any]] = []
    try:
        gen = conn.extend.standard.paged_search(
            str(c["base_dn"]).strip(),
            str(c["filter"]).strip() or "(objectClass=person)",
            search_scope=SUBTREE,
            attributes=attrs,
            paged_size=500,
            generator=True,
        )
        for item in gen:
            if item.get("type") != "searchResEntry":
                continue
            at = item.get("attributes", {})
            name = _first(at.get(str(c["attr_name"]))) or _first(at.get("cn"))
            if not name:
                continue
            out.append({
                "dn": str(item["dn"]), "full_name": name[:128],
                "position": (_first(at.get(str(c["attr_position"]))) or "")[:128] or None,
                "department": (_first(at.get(str(c["attr_department"]))) or "")[:128] or None,
                "phone": _first(at.get(str(c["attr_phone"]))),
                "mobile": _first(at.get(str(c["attr_mobile"]))),
                "email": _first(at.get(str(c["attr_email"]))),
                "dismissed": _disabled(_first(at.get("userAccountControl"))),
            })  # fmt: skip
            if len(out) >= MAX_ENTRIES:
                break
    except LDAPException as e:
        raise LdapError(f"Каталог вернул ошибку: {e}") from e
    finally:
        conn.unbind()
    return out


def _disabled(uac: str | None) -> bool:
    """В AD бит 2 в userAccountControl — учётная запись отключена (человек уволен)."""
    try:
        return bool(int(uac or 0) & 2)
    except ValueError:
        return False


def check(db: Session) -> dict[str, Any]:
    """Соединиться и посчитать записи; ошибки превращаются в понятный ответ."""
    try:
        rows = fetch(db)
    except LdapError as e:
        return {"ok": False, "message": str(e)}
    return {"ok": True, "message": f"Подключение работает, найдено записей: {len(rows)}",
            "count": len(rows), "sample": rows[:5]}  # fmt: skip


def _digits(s: str | None) -> str:
    return re.sub(r"\D", "", s or "")


def _extension_map(db: Session) -> dict[str, int]:
    return {e.number: e.id for e in db.scalars(
        select(Extension).where(Extension.is_deleted.is_(False)))}  # fmt: skip


def _match_extension(phone: str | None, numbers: dict[str, int]) -> int | None:
    d = _digits(phone)
    if not d:
        return None
    if d in numbers:
        return numbers[d]
    return numbers.get(d[-4:]) if len(d) > 4 and d[-4:] in numbers else None


def _mobile(v: str | None) -> str | None:
    return v if v and MOBILE_OK.match(v) else None


def _scope(stmt: Any, scope: str) -> Any:
    like = DirectoryEntry.ldap_dn.like("1c:%")
    return stmt.where(like if scope == "onec" else DirectoryEntry.ldap_dn.not_like("1c:%"))


def _fields(r: dict[str, Any], ext_id: int | None) -> tuple[Any, ...]:
    return (str(r["full_name"]), r["position"], r["department"], ext_id,
            _mobile(r["mobile"]), r.get("email"),
            "dismissed" if r.get("dismissed") else "active")  # fmt: skip


def _current(e: DirectoryEntry) -> tuple[Any, ...]:
    return (e.full_name, e.position, e.department, e.extension_id, e.mobile, e.email, e.status)


def plan(db: Session, rows: list[dict[str, Any]], scope: str = "ldap") -> dict[str, Any]:
    numbers = _extension_map(db)
    have = {e.ldap_dn: e for e in db.scalars(_scope(
        select(DirectoryEntry).where(DirectoryEntry.ldap_dn.is_not(None),
                                     DirectoryEntry.is_deleted.is_(False)), scope))}  # fmt: skip
    seen = {r["dn"] for r in rows}
    new, upd = [], []
    for r in rows:
        e = have.get(str(r["dn"]))
        ext_id = _match_extension(r["phone"], numbers)
        view = {"full_name": r["full_name"], "position": r["position"],
                "department": r["department"], "email": r.get("email"),
                "number": next((n for n, i in numbers.items() if i == ext_id), None),
                "mobile": _mobile(r["mobile"]),
                "dismissed": bool(r.get("dismissed"))}  # fmt: skip
        if e is None:
            new.append(view)
        elif _current(e) != _fields(r, ext_id):
            upd.append(view)
    gone = [e.full_name for dn, e in have.items() if dn not in seen]
    return {"total": len(rows), "new": len(new), "updated": len(upd), "missing": len(gone),
            "dismissed": sum(1 for r in rows if r.get("dismissed")),
            "remove_missing": bool(get_setting(db, f"{scope}.remove_missing")),
            "sample_new": new[:10], "sample_missing": gone[:10]}  # fmt: skip


def apply(
    db: Session, rows: list[dict[str, Any]], user_id: int | None, scope: str = "ldap"
) -> dict[str, int]:
    numbers = _extension_map(db)
    have = {e.ldap_dn: e for e in db.scalars(_scope(
        select(DirectoryEntry).where(DirectoryEntry.ldap_dn.is_not(None)), scope))}  # fmt: skip
    seen: set[str] = set()
    new = upd = removed = 0
    for r in rows:
        dn = str(r["dn"])
        seen.add(dn)
        e = have.get(dn)
        ext_id = _match_extension(r["phone"], numbers)
        vals = _fields(r, ext_id)
        dismissed = vals[6] == "dismissed"
        if e is None:
            e = DirectoryEntry(ldap_dn=dn, updated_by=user_id, full_name=vals[0])
            db.add(e)
            new += 1
            before = None
        else:
            before = _current(e) + (e.is_deleted,)
        (e.full_name, e.position, e.department, e.extension_id, e.mobile, e.email,
         e.status) = vals  # fmt: skip
        if dismissed:
            e.show_on_phones = False  # уволенного телефоны не показывают
            e.dismissed_at = e.dismissed_at or clock.utcnow()
        else:
            e.dismissed_at = None
        if e.is_deleted:
            e.is_deleted = False
            e.deleted_at = None
        if before is not None and before != vals + (False,):
            e.updated_by = user_id
            upd += 1
    if get_setting(db, f"{scope}.remove_missing"):
        for dn, e in have.items():
            if dn not in seen and not e.is_deleted:
                e.is_deleted = True
                e.deleted_at = clock.utcnow()
                removed += 1
    db.flush()
    return {"new": new, "updated": upd, "removed": removed, "total": len(rows),
            "dismissed": sum(1 for r in rows if r.get("dismissed"))}  # fmt: skip


def sync_due(db: Session, scope: str = "ldap") -> bool:
    hours = int(get_setting(db, f"{scope}.sync_hours"))
    if hours <= 0 or not get_setting(db, f"{scope}.enabled"):
        return False
    last = (get_setting(db, f"{scope}.last_sync") or {}).get("at")
    if not last:
        return True
    from datetime import datetime  # noqa: PLC0415

    return clock.utcnow() - datetime.fromisoformat(last) >= timedelta(hours=hours)
