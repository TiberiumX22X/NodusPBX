"""Выгрузка и загрузка всей конфигурации станции одним файлом.

В файл входят номера, группы, маршруты, очереди, меню, расписания, конференции, телефоны, правила
антифрода, сценарии тревоги, ящики голосовой почты, получатели webhook, каналы уведомлений и общие
настройки (кроме сетевых и путей конкретного узла). Не входят: пользователи и роли, звуковые файлы,
журнал звонков, записи, сообщения голосовой почты. Файл шифруется парольной фразой; секреты внутри
расшифрованы и при загрузке шифруются ключом той станции, на которую загружают.
"""

from __future__ import annotations

import base64
import json
import os
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import Date, DateTime, Time, delete, func, select, text
from sqlalchemy.orm import Session

from nodus import asterisk_sync, clock, security
from nodus.db import Base
from nodus.models import (
    AlertScenario,
    CallForward,
    CallQueue,
    CallQueueMember,
    CallWebhook,
    ConferenceGroup,
    ConferenceGroupMember,
    ConferenceModerator,
    ConferenceRoom,
    ConferenceSchedule,
    ConferenceTemplate,
    Device,
    DeviceKey,
    DialDirection,
    DialProfile,
    DialRule,
    DirectoryEntry,
    Extension,
    ExtensionGroup,
    ExtensionSecret,
    FraudRule,
    Group,
    InboundRoute,
    IvrMenu,
    IvrOption,
    KeyTemplate,
    KeyTemplateItem,
    NotificationChannel,
    NumberListEntry,
    NumberplanRange,
    NumberRange,
    OutboundRoute,
    PhoneModel,
    PhoneProfile,
    RingGroup,
    RingGroupMember,
    Schedule,
    ScheduleHoliday,
    Setting,
    Trunk,
    VoicemailBox,
)

MAGIC = b"NODUSCFG1\n"
FORMAT = "nodus-config"
VERSION = 1

# (раздел = имя таблицы, модель) в порядке зависимостей: родители раньше потомков
SECTIONS: list[tuple[str, type]] = [
    ("number_ranges", NumberRange),
    ("dial_profiles", DialProfile),
    ("dial_directions", DialDirection),
    ("dial_rules", DialRule),
    ("extensions", Extension),
    ("extension_secrets", ExtensionSecret),
    ("groups", Group),
    ("extension_groups", ExtensionGroup),
    ("directory_entries", DirectoryEntry),
    ("numberplan_ranges", NumberplanRange),
    ("call_forwards", CallForward),
    ("trunks", Trunk),
    ("outbound_routes", OutboundRoute),
    ("inbound_routes", InboundRoute),
    ("ring_groups", RingGroup),
    ("ring_group_members", RingGroupMember),
    ("call_queues", CallQueue),
    ("call_queue_members", CallQueueMember),
    ("ivr_menus", IvrMenu),
    ("ivr_options", IvrOption),
    ("schedules", Schedule),
    ("schedule_holidays", ScheduleHoliday),
    ("conference_rooms", ConferenceRoom),
    ("conference_moderators", ConferenceModerator),
    ("conference_groups", ConferenceGroup),
    ("conference_group_members", ConferenceGroupMember),
    ("conference_templates", ConferenceTemplate),
    ("conference_schedules", ConferenceSchedule),
    ("phone_models", PhoneModel),
    ("key_templates", KeyTemplate),
    ("key_template_items", KeyTemplateItem),
    ("phone_profiles", PhoneProfile),
    ("devices", Device),
    ("device_keys", DeviceKey),
    ("fraud_rules", FraudRule),
    ("number_list_entries", NumberListEntry),
    ("alert_scenarios", AlertScenario),
    ("voicemail_boxes", VoicemailBox),
    ("call_webhooks", CallWebhook),
    ("notification_channels", NotificationChannel),
]
TITLES = {
    "phone_profiles": "Профили телефонов",
    "number_ranges": "Диапазоны номеров", "dial_profiles": "Профили набора",
    "dial_directions": "Направления", "dial_rules": "Правила набора",
    "extensions": "Добавочные номера", "extension_secrets": "Пароли SIP добавочных",
    "groups": "Группы", "extension_groups": "Состав групп",
    "directory_entries": "Справочник", "numberplan_ranges": "План нумерации",
    "call_forwards": "Переадресации", "trunks": "Линии (транки)",
    "outbound_routes": "Исходящие маршруты", "inbound_routes": "Входящие маршруты",
    "ring_groups": "Группы вызова", "ring_group_members": "Состав групп вызова",
    "call_queues": "Очереди", "call_queue_members": "Состав очередей",
    "ivr_menus": "Голосовые меню", "ivr_options": "Пункты голосовых меню",
    "schedules": "Расписания", "schedule_holidays": "Праздники расписаний",
    "conference_rooms": "Конференции", "conference_moderators": "Модераторы конференций",
    "conference_groups": "Группы конференций",
    "conference_group_members": "Состав групп конференций",
    "conference_templates": "Шаблоны конференций",
    "conference_schedules": "Расписание конференций",
    "phone_models": "Модели телефонов", "key_templates": "Шаблоны клавиш",
    "key_template_items": "Клавиши шаблонов", "devices": "Телефоны",
    "device_keys": "Клавиши телефонов",
    "fraud_rules": "Правила антифрода", "number_list_entries": "Чёрный и белый списки",
    "alert_scenarios": "Сценарии тревоги", "voicemail_boxes": "Ящики голосовой почты",
    "call_webhooks": "Получатели webhook", "notification_channels": "Каналы уведомлений",
    "settings": "Общие настройки",
}  # fmt: skip
# столбцы с зашифрованными секретами: в файле лежат расшифрованными
SECRET_COLS = {
    "extension_secrets": "secret_value",
    "trunks": "auth_password_encrypted",
    "notification_channels": "secret_encrypted",
    "call_webhooks": "secret_encrypted",
}
# настройки узла: сеть, пути, высокая доступность и т. п.; на другую станцию не переносятся
SKIP_SETTINGS = ("network.", "ha.", "node.", "update.", "tls.", "os.")
SKIP_SETTING_KEYS = {
    "transcribe.dir",
    "voicemail.dir",
    "backup.dir",
    "archive.path",
    "recordings.dir",
}


class ConfigError(Exception):
    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def _skip_setting(key: str) -> bool:
    return key.startswith(SKIP_SETTINGS) or key in SKIP_SETTING_KEYS


# ---------- шифрование файла ----------


def _key(passphrase: str, salt: bytes) -> bytes:
    kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode()))


def seal(payload: dict[str, Any], passphrase: str) -> bytes:
    salt = os.urandom(16)
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    return MAGIC + salt + Fernet(_key(passphrase, salt)).encrypt(raw)


def unseal(blob: bytes, passphrase: str) -> dict[str, Any]:
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 17:
        raise ConfigError("Это не файл конфигурации NodusPBX")
    salt = blob[len(MAGIC) : len(MAGIC) + 16]
    try:
        raw = Fernet(_key(passphrase, salt)).decrypt(blob[len(MAGIC) + 16 :])
    except InvalidToken as e:
        raise ConfigError("Неверная парольная фраза или файл повреждён") from e
    data = json.loads(raw)
    if data.get("format") != FORMAT or int(data.get("version", 0)) > VERSION:
        raise ConfigError("Файл создан несовместимой версией NodusPBX")
    return data  # type: ignore[no-any-return]


# ---------- значения ----------


def _ser(col: Any, v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, datetime | date | time):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def _de(col: Any, v: Any) -> Any:
    if v is None:
        return None
    t = col.type
    try:
        if isinstance(t, DateTime):
            return datetime.fromisoformat(v)
        if isinstance(t, Date):
            return date.fromisoformat(v)
        if isinstance(t, Time):
            return time.fromisoformat(v)
    except (TypeError, ValueError) as e:
        raise ConfigError(f"Неверное значение {col.table.name}.{col.name}: {v!r}") from e
    return v


def _secret_out(value: str | None) -> str | None:
    if not value:
        return value
    try:
        return security.decrypt(value)
    except Exception:  # noqa: BLE001 — чужой ключ: секрет не выгружаем
        return None


# ---------- выгрузка ----------


def export_payload(db: Session) -> dict[str, Any]:
    sections: dict[str, list[dict[str, Any]]] = {}
    for name, model in SECTIONS:
        cols = model.__table__.columns
        rows = []
        for obj in db.scalars(select(model).order_by(model.id)):  # type: ignore[attr-defined]
            row = {c.name: _ser(c, getattr(obj, c.key)) for c in cols}
            sc = SECRET_COLS.get(name)
            if sc:
                row[sc] = _secret_out(row[sc])
            rows.append(row)
        sections[name] = rows
    settings = {
        r.key: r.value for r in db.scalars(select(Setting).order_by(Setting.key))
        if not _skip_setting(r.key)
    }  # fmt: skip
    return {
        "format": FORMAT, "version": VERSION, "exported_at": clock.utcnow().isoformat(),
        "sections": sections, "settings": settings,
    }  # fmt: skip


def export_file(db: Session, passphrase: str) -> bytes:
    check_passphrase(passphrase)
    return seal(export_payload(db), passphrase)


def check_passphrase(p: str) -> None:
    if len(p) < 8:
        raise ConfigError("Парольная фраза не короче 8 знаков")


# ---------- загрузка ----------


def _table_of(model: type) -> Any:
    return model.__table__  # type: ignore[attr-defined]


def preview(db: Session, data: dict[str, Any]) -> dict[str, Any]:
    secs = data.get("sections", {})
    items = []
    for name, model in SECTIONS:
        have = db.scalar(select(func.count()).select_from(_table_of(model))) or 0
        items.append({"section": name, "title": TITLES[name], "current": have,
                      "file": len(secs.get(name, []))})  # fmt: skip
    st = data.get("settings", {})
    cur = db.scalar(select(func.count()).select_from(Setting)) or 0
    items.append(
        {"section": "settings", "title": TITLES["settings"], "current": cur, "file": len(st)}
    )
    return {"exported_at": data.get("exported_at"), "sections": items, "warnings": warnings(data)}


def warnings(data: dict[str, Any]) -> list[str]:
    out = [
        "Звуковые файлы, пользователи, журнал звонков, записи и голосовая почта не переносятся; "
        "ссылки на отсутствующие звуки будут очищены.",
        "Все добавочные номера, маршруты, очереди и другие разделы станции будут заменены "
        "содержимым файла; сообщения голосовой почты и жалобы по удаляемым добавочным пропадут.",
    ]
    unknown = [k for k in data.get("sections", {}) if k not in {n for n, _ in SECTIONS}]
    if unknown:
        out.append("Неизвестные разделы файла пропущены: " + ", ".join(sorted(unknown)))
    return out


def _order_self(rows: list[dict[str, Any]], fk_cols: list[str]) -> list[dict[str, Any]]:
    """Родители раньше потомков для таблиц со ссылкой на себя."""
    if not fk_cols:
        return rows
    ids = {r["id"] for r in rows}
    done: set[Any] = set()
    out: list[dict[str, Any]] = []
    left = list(rows)
    while left:
        step = [
            r for r in left
            if all(r.get(c) is None or r[c] not in ids or r[c] in done for c in fk_cols)
        ]  # fmt: skip
        if not step:  # цикл ссылок: вставляем как есть, ссылку обнулит _fix
            step = left[:1]
        for r in step:
            done.add(r["id"])
            out.append(r)
        left = [r for r in left if r not in step]
    return out


def apply(db: Session, data: dict[str, Any]) -> dict[str, int]:
    """Заменить конфигурацию содержимым файла. Вызывающий делает commit."""
    secs: dict[str, list[dict[str, Any]]] = data.get("sections", {})
    included = {n: {r["id"] for r in secs.get(n, [])} for n, _ in SECTIONS}
    table_to_section = {_table_of(m).name: n for n, m in SECTIONS}
    for _n, model in reversed(SECTIONS):
        db.execute(delete(model))
    db.flush()
    counts: dict[str, int] = {}
    cleared = 0
    outside: dict[str, set[Any]] = {}
    for name, model in SECTIONS:
        tbl = _table_of(model)
        cols = {c.name: c for c in tbl.columns}
        secret = SECRET_COLS.get(name)
        fks = {}
        for c in tbl.columns:
            for fk in c.foreign_keys:
                fks[c.name] = fk.column.table.name
        self_cols = [c for c, t in fks.items() if t == tbl.name]
        rows = _order_self(secs.get(name, []), self_cols)
        inserted = 0
        for raw in rows:
            row: dict[str, Any] = {}
            for cname, col in cols.items():
                v = raw.get(cname)
                if name == "dial_rules" and cname == "match_type":
                    v = raw.get(cname) or "prefix"
                if name == "conference_templates" and cname == "muted_member_ids":
                    v = raw.get(cname) or []
                if name == "conference_group_members" and cname == "start_muted":
                    v = bool(raw.get(cname, False))
                if name == "conference_schedules" and cname == "enabled":
                    # Перенос конфигурации не должен самопроизвольно вызывать телефоны.
                    v = False
                if name in ("devices", "phone_profiles") and cname == "params":
                    from nodus.phone_profiles import validate_overrides

                    try:
                        v = validate_overrides(v or {})
                    except ValueError as e:
                        raise ConfigError(str(e)) from e
                if cname in fks and v is not None:
                    target = fks[cname]
                    if target == "users":
                        v = None
                    elif target in table_to_section:
                        sect = table_to_section[target]
                        if v not in included[sect]:
                            v = None
                    else:  # звуки и прочее, чего в файле нет: оставляем, если есть на станции
                        if target not in outside:
                            outside[target] = set(db.scalars(text(f"SELECT id FROM {target}")))  # noqa: S608
                        if v not in outside[target]:
                            v = None
                            cleared += 1
                    if v is None and not col.nullable:
                        raise ConfigError(
                            f"{TITLES[name]}: запись {raw.get('id')} ссылается на отсутствующую "
                            f"запись ({cname})")  # fmt: skip
                if cname == secret and v:
                    v = security.encrypt(v)
                row[cname] = _de(col, v)
            for cn in self_cols:
                if row[cn] is not None and row[cn] not in {r["id"] for r in rows}:
                    row[cn] = None
            db.execute(tbl.insert().values(**row))
            inserted += 1
        counts[name] = inserted
    # настройки: обновляем только существующие ключи, не узловые
    n = 0
    for key, value in data.get("settings", {}).items():
        if _skip_setting(key):
            continue
        cur = db.scalar(select(Setting).where(Setting.key == key))
        if cur is not None and type(cur.value) is type(value):
            cur.value = value
            n += 1
    counts["settings"] = n
    counts["_cleared_links"] = cleared
    for _n, model in SECTIONS:
        t = _table_of(model).name
        db.execute(text(
            f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), "  # noqa: S608
            f"COALESCE((SELECT max(id) FROM {t}), 1), (SELECT count(*) > 0 FROM {t}))"
        ))  # fmt: skip
    db.flush()
    return counts


def import_file(db: Session, blob: bytes, passphrase: str, *, confirm: bool) -> dict[str, Any]:
    data = unseal(blob, passphrase)
    if not confirm:
        return {"applied": False, **preview(db, data)}
    counts = apply(db, data)
    db.commit()
    asterisk_sync.sync(db)
    return {"applied": True, "counts": counts, "warnings": warnings(data)}


__all__ = ["Base", "ConfigError", "export_file", "import_file", "unseal"]
