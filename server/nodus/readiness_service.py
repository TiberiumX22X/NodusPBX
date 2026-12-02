"""Read-only обзор настроек. Не вызывает боевой callplan или фоновые проверки."""

from __future__ import annotations

import ipaddress
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import (
    apply_service,
    backup_service,
    callflow_service,
    clock,
    diag_service,
    disk_service,
    routing_service,
    sound_pack,
    tls_service,
)
from nodus import numbering_service as ns
from nodus.models import (
    CallQueue,
    CallQueueMember,
    ConferenceRoom,
    Device,
    DialDirection,
    Extension,
    Group,
    InboundRoute,
    IvrMenu,
    IvrOption,
    NotificationChannel,
    NumberRange,
    OutboundRoute,
    RingGroup,
    RingGroupMember,
    Schedule,
    Setting,
    TlsCertificate,
    Trunk,
)
from nodus.stationtime import station_tz

KEYS = (
    "provisioning.enabled",
    "provisioning.sip_port",
    "provisioning.sip_server",
    "provisioning.base_url",
    "provisioning.http_port",
    "provisioning.allowed_networks",
    "sip.udp_port",
    "sip.tcp_port",
    "sip.tls_port",
    "portal.port",
    "sounds.language",
    "backup.enabled",
    "backup.schedule",
    "backup.hour",
    "backup.weekday",
    "backup.days",
)
LINKS = {
    "numbers": ("#/extensions?tab=ranges", "extensions.edit"),
    "directions": ("#/numbering", "extensions.edit"),
    "routing": ("#/routing", "routes.edit"),
    "callflow": ("#/callflow", "routes.edit"),
    "phones": ("#/devices", "devices.edit"),
    "provisioning": ("#/settings?section=phones", "settings.edit"),
    "tls": ("#/certs", "nodes.manage"),
    "backups": ("#/backups", "nodes.manage"),
    "disk": ("#/settings?section=disk", "settings.edit"),
    "sounds": ("#/sounds", "routes.edit"),
    "apply": ("#/settings", "settings.edit"),
    "notifications": ("#/events", "settings.edit"),
    "time": ("#/os", "nodes.manage"),
    "runtime": ("#/maintenance", "nodes.manage"),
}
STATUSES = ("error", "warning", "unknown", "pass", "unused")


def report(
    db: Session,
    permissions: set[str],
    *,
    caller: str | None = None,
    dialled: str | None = None,
) -> dict[str, Any]:
    now = clock.utcnow()
    checks: list[dict[str, Any]] = []
    settings = dict(
        db.execute(select(Setting.key, Setting.value).where(Setting.key.in_(KEYS))).all()
    )

    def add(
        code: str, area: str, title: str, status: str, detail: str, items: list[str] | None = None
    ) -> None:
        link, perm = LINKS[area]
        checks.append(
            {
                "id": code,
                "area": area,
                "title": title,
                "status": status,
                "detail": detail,
                "items": (items or [])[:15],
                "omitted": max(0, len(items or []) - 15),
                "href": link if perm in permissions else None,
            }
        )

    def run(code: str, area: str, title: str, fn: Any) -> None:
        # Исключение не включается в JSON: оно может содержать пути или SQL-параметры.
        start = len(checks)
        try:
            with db.no_autoflush:
                fn()
        except Exception:
            del checks[start:]
            add(
                code,
                area,
                title,
                "unknown",
                "Не удалось получить данные. Проверьте раздел диагностики.",
            )

    def numbers() -> None:
        ranges = list(db.scalars(select(NumberRange)))
        owners: dict[str, list[str]] = {}
        for model, name in (
            (Extension, "добавочный"),
            (RingGroup, "группа вызова"),
            (ConferenceRoom, "конференция"),
            (CallQueue, "очередь"),
            (IvrMenu, "IVR"),
        ):
            query = select(model.id, model.number)
            if model is Extension:
                query = query.where(Extension.is_deleted.is_(False))
            for rid, number in db.execute(query):
                owners.setdefault(number, []).append(f"{name} #{rid}")
        collisions = [f"{n}: {', '.join(v)}" for n, v in owners.items() if len(v) > 1]
        outside = [
            n
            for n in owners
            if not any(
                len(r.range_start) == len(n) and r.range_start <= n <= r.range_end for r in ranges
            )
        ]
        add(
            "number-collisions",
            "numbers",
            "Уникальность номеров",
            "error" if collisions else "pass" if owners else "unused",
            "Каждый номер должен иметь одно назначение."
            if collisions
            else f"Проверено номеров: {len(owners)}.",
            collisions,
        )
        add(
            "number-ranges",
            "numbers",
            "Номера и диапазоны",
            "warning" if outside else "pass" if ranges else "unused",
            "Номер вне диапазона может определяться как внешний."
            if outside
            else f"Диапазонов: {len(ranges)}.",
            outside,
        )

    def directions() -> None:
        rows = list(db.scalars(select(DialDirection)))
        pairs = [(r.id, p) for r in rows if r.kind == "prefix" for p in r.prefixes or []]
        prefixes: dict[str, set[int]] = {}
        for rid, prefix in pairs:
            prefixes.setdefault(prefix, set()).add(rid)
        duplicates = sorted(p for p, owners in prefixes.items() if len(owners) > 1)
        overlaps = sorted(
            {f"{p} / {p[:i]}" for p in prefixes for i in range(1, len(p)) if p[:i] in prefixes}
        )
        add(
            "prefix-duplicates",
            "directions",
            "Однозначность направлений",
            "error" if duplicates else "pass",
            "Одинаковый префикс назначен разным направлениям."
            if duplicates
            else "Одинаковых префиксов разных направлений нет.",
            duplicates,
        )
        add(
            "prefix-overlaps",
            "directions",
            "Пересечения префиксов",
            "warning" if overlaps else "pass",
            "Выбирается самый длинный префикс. Проверьте, что это ожидается."
            if overlaps
            else "Пересечений разной длины нет.",
            overlaps,
        )
        active = list(
            db.scalars(select(OutboundRoute.prefix).where(OutboundRoute.enabled.is_(True)))
        )
        empty = [f"Направление #{r.id}" for r in rows if r.kind == "prefix" and not r.prefixes]
        add(
            "prefix-empty",
            "directions",
            "Префиксы внешних направлений",
            "warning" if active and empty else "unused" if not active else "pass",
            "Есть исходящие маршруты и направления без префиксов; права могут не распознать набор."
            if active and empty
            else "Внешние маршруты не используются."
            if not active
            else "Префиксы заданы.",
            empty if active else [],
        )

    def routing() -> None:
        trunks = {
            r.id: r
            for r in db.execute(
                select(
                    Trunk.id,
                    Trunk.enabled,
                    Trunk.is_deleted,
                    Trunk.last_check_ok,
                    Trunk.last_check_at,
                )
            )
        }
        routes = list(db.scalars(select(OutboundRoute).where(OutboundRoute.enabled.is_(True))))
        errors, warnings = [], []
        for route in routes:
            primary = trunks.get(route.trunk_id)
            backup = trunks.get(route.backup_trunk_id)

            def usable(t: Any) -> bool:
                return t is not None and t.enabled and not t.is_deleted

            if not usable(primary) and not usable(backup):
                errors.append(f"Маршрут #{route.id}: нет включённого транка")
            elif not usable(primary):
                warnings.append(f"Маршрут #{route.id}: доступен только резервный транк")
            if route.backup_trunk_id and not usable(backup):
                warnings.append(f"Маршрут #{route.id}: резервный транк выключен или удалён")
            if route.backup_trunk_id == route.trunk_id:
                warnings.append(f"Маршрут #{route.id}: основной и резервный транк совпадают")
        add(
            "outbound-trunks",
            "routing",
            "Маршруты и транки",
            "error" if errors else "warning" if warnings else "pass" if routes else "unused",
            f"Включённых исходящих маршрутов: {len(routes)}. "
            "Это проверка настройки, не связи с оператором.",
            errors + warnings,
        )
        failed = [
            f"Транк #{r.id}"
            for r in trunks.values()
            if r.enabled and not r.is_deleted and r.last_check_ok is False
        ]
        add(
            "trunk-observations",
            "routing",
            "Последние замеры внешних линий",
            "warning" if failed else "unknown" if routes else "unused",
            "Последний сохранённый замер содержит ошибки; его давность проверяйте в линиях."
            if failed
            else "Свежий сетевой тест не запускался. Доступность оператора этим "
            "отчётом не подтверждается.",
            failed,
        )

    def destinations() -> None:
        issues: list[str] = []

        def validate(kind: str, rid: int | None, label: str) -> None:
            if kind == "none":
                return
            if kind == "group":
                target = db.get(Group, rid) if rid else None
                valid = target is not None
            else:
                model = Schedule if kind == "schedule" else callflow_service.DEST_MODELS.get(kind)
                target = db.get(model, rid) if model and rid else None
                valid = (
                    target is not None
                    and not getattr(target, "is_deleted", False)
                    and getattr(target, "status", "active") == "active"
                    and getattr(target, "enabled", True)
                )
            if not valid:
                issues.append(label)

        for r in db.scalars(select(InboundRoute).where(InboundRoute.enabled.is_(True))):
            validate(
                r.dest_type,
                r.extension_id
                if r.dest_type == "extension"
                else r.group_id
                if r.dest_type == "group"
                else r.dest_id,
                f"Входящий маршрут #{r.id}",
            )
        for s in db.scalars(select(Schedule)):
            validate(s.main_type, s.main_id, f"Расписание #{s.id}: рабочее время")
            validate(s.alt_type, s.alt_id, f"Расписание #{s.id}: вне рабочего времени")
        for model, label, field in (
            (RingGroup, "Группа вызова", "fallback"),
            (CallQueue, "Очередь", "fallback"),
            (IvrMenu, "IVR", "fail"),
        ):
            for r in db.scalars(select(model)):
                validate(
                    getattr(r, field + "_type"),
                    getattr(r, field + "_id"),
                    f"{label} #{r.id}: резервное назначение",
                )
        for r in db.scalars(select(IvrOption)):
            validate(r.dest_type, r.dest_id, f"IVR #{r.ivr_id}: клавиша {r.digit}")
        add(
            "destinations",
            "callflow",
            "Назначения сценариев",
            "error" if issues else "pass",
            "Есть отсутствующие или выключенные назначения."
            if issues
            else "Проверены сохранённые ссылки; циклы и полный путь вызова не моделировались.",
            issues,
        )
        empty = []
        for model, member, key, label in (
            (CallQueue, CallQueueMember, "queue_id", "Очередь"),
            (RingGroup, RingGroupMember, "ring_group_id", "Группа вызова"),
        ):
            for r in db.scalars(select(model)):
                active = db.scalar(
                    select(member.id)
                    .join(Extension, Extension.id == member.extension_id)
                    .where(
                        getattr(member, key) == r.id,
                        Extension.is_deleted.is_(False),
                        Extension.status == "active",
                    )
                    .limit(1)
                )
                if active is None:
                    empty.append(f"{label} #{r.id}: нет включённых участников")
        add(
            "empty-groups",
            "callflow",
            "Состав очередей и групп",
            "warning" if empty else "pass",
            "Проверьте состав или резервное назначение; регистрация участников не проверялась.",
            empty,
        )

    def provisioning() -> None:
        count = len(db.scalars(select(Device.id).where(Device.is_deleted.is_(False))).all())
        if not settings["provisioning.enabled"]:
            add(
                "provisioning",
                "provisioning",
                "HTTP-автонастройка",
                "warning" if count else "unused",
                "Выдача конфигураций выключена.",
            )
            return
        url = urlsplit(str(settings["provisioning.base_url"]))
        issues = []
        if not str(settings["provisioning.sip_server"] or "").strip():
            issues.append("Не задан выдаваемый адрес SIP-сервера")
        if int(settings["provisioning.http_port"]) == int(settings["portal.port"]):
            issues.append("Порт HTTP-автонастройки совпадает с портом портала")
        if url.scheme != "http" or not url.hostname or url.username or url.password:
            issues.append("Адрес автонастройки должен быть HTTP без встроенных учётных данных")
        if (url.port or 80) != int(settings["provisioning.http_port"]):
            issues.append("Порт адреса автонастройки не совпадает с портом HTTP-службы")
        if int(settings["provisioning.sip_port"]) not in {
            int(settings[k]) for k in ("sip.udp_port", "sip.tcp_port", "sip.tls_port")
        } - {0}:
            issues.append(
                "Выдаваемый SIP-порт не совпадает с включёнными портами станции; "
                "если используется внешний шлюз/NAT, подтвердите это отдельно"
            )
        networks = settings["provisioning.allowed_networks"]
        if not networks:
            issues.append("Не заданы разрешённые сети телефонов")
        elif any(ipaddress.ip_network(n, strict=False).prefixlen == 0 for n in networks):
            issues.append("Выдача конфигураций разрешена для всех адресов")
        add(
            "provisioning",
            "provisioning",
            "HTTP-автонастройка",
            "warning" if issues else "pass",
            "Проверены адрес, порты и ограничения сетей. Доступ с телефона и "
            "содержимое его конфигурации не проверялись.",
            issues,
        )
        devices = list(
            db.execute(
                select(Device.id, Device.extension_id, Device.last_fetch_at).where(
                    Device.is_deleted.is_(False)
                )
            )
        )
        pending = [
            f"Аппарат #{r.id}: "
            + ("не назначен номер" if r.extension_id is None else "ещё не запрашивал настройку")
            for r in devices
            if r.extension_id is None or r.last_fetch_at is None
        ]
        add(
            "phone-fetch",
            "phones",
            "Назначение и получение конфигурации",
            "warning" if pending else "pass" if devices else "unused",
            f"Аппаратов: {len(devices)}. "
            "Запрос конфигурации не доказывает её принятие или регистрацию.",
            pending,
        )

    def tls() -> None:
        r = db.execute(
            select(
                TlsCertificate.https_enabled,
                TlsCertificate.not_after,
                TlsCertificate.cert_pem.is_not(None).label("has_cert"),
            )
        ).first()
        if not r:
            add("tls", "tls", "HTTPS портала", "unknown", "Нет данных о сертификате.")
        elif not r.https_enabled:
            add(
                "tls",
                "tls",
                "HTTPS портала",
                "warning",
                "HTTPS выключен; браузерные функции диспетчера могут быть недоступны.",
            )
        elif not r.has_cert or not r.not_after:
            add(
                "tls",
                "tls",
                "HTTPS портала",
                "error",
                "HTTPS включён, но сертификат или срок его действия отсутствует.",
            )
        else:
            days = (r.not_after - now).days
            add(
                "tls",
                "tls",
                "HTTPS портала",
                "error"
                if r.not_after <= now
                else "warning"
                if days <= tls_service.WARN_DAYS
                else "pass",
                f"Срок сертификата: {r.not_after.isoformat()}. "
                "Доверие браузера, имя и фактический TLS-сеанс не проверялись.",
            )

    def backups() -> None:
        if not settings["backup.enabled"]:
            add(
                "backups",
                "backups",
                "Автоматические копии",
                "warning",
                "Автокопирование выключено. Убедитесь, что существует другой "
                "порядок резервирования.",
            )
            return
        local = now.astimezone(station_tz(db, strict=True))
        names = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
        mode = settings["backup.schedule"]
        days = (
            set(names)
            if mode == "daily"
            else {settings["backup.weekday"]}
            if mode == "weekly"
            else set(settings["backup.days"])
            if mode == "days"
            else set()
        )
        if not days or not days.issubset(names):
            add(
                "backups",
                "backups",
                "Автоматические копии",
                "error",
                "Расписание копий не содержит корректных дней.",
            )
            return
        expected = max(
            t
            for offset in range(8)
            if (
                t := local.replace(
                    hour=int(settings["backup.hour"]), minute=0, second=0, microsecond=0
                )
                - timedelta(days=offset)
            )
            <= local
            and names[t.weekday()] in days
        )
        rows = [r for r in backup_service.listing(db) if r["kind"] == "auto" and r["size"] > 0]
        latest = max((datetime.fromisoformat(r["created_at"]) for r in rows), default=None)
        add(
            "backups",
            "backups",
            "Автоматические копии",
            "pass" if latest and latest >= expected else "warning",
            f"Последний файл автокопии: {latest.isoformat() if latest else 'не найден'}. "
            f"Последний срок по расписанию: {expected.isoformat()}. "
            "Проверена только дата/размер файла, не его целостность или восстановление.",
        )

    def disks() -> None:
        for r in disk_service.status(db):
            add(
                "disk-" + r["code"],
                "disk",
                "Диск: " + r["name"],
                "unknown" if not r["available"] else r["level"] or "pass",
                f"Занято {r['percent']} %. Пороги взяты из настроек станции."
                if r["available"]
                else "Не удалось прочитать состояние раздела.",
            )

    def voices() -> None:
        lang = settings["sounds.language"]
        if not lang:
            add(
                "voices",
                "sounds",
                "Язык голосовых сообщений",
                "warning",
                "Язык не выбран; могут использоваться стандартные сообщения Asterisk.",
            )
        elif lang != sound_pack.LANG:
            add(
                "voices",
                "sounds",
                "Язык голосовых сообщений",
                "unknown",
                "Выбран другой язык. Пакет этой проверкой не исследовался.",
            )
        else:
            st = sound_pack.status(db)
            add(
                "voices",
                "sounds",
                "Русский голосовой пакет",
                "pass" if st["installed"] and st["linked"] else "warning",
                "Файлы и ссылка пакета найдены. Фактическое проигрывание не проверялось."
                if st["installed"] and st["linked"]
                else "Не найден аудиопакет или ссылка Asterisk на него.",
            )

    def apply() -> None:
        st = apply_service.status(db)
        status = "warning" if st["pending"] or st["state"] in ("running", "failed") else "pass"
        add(
            "apply",
            "apply",
            "Применение сетевых настроек",
            status,
            "Настройки отличаются от применённого отпечатка или операция не "
            "завершилась успешно. Ничего не применялось."
            if status == "warning"
            else "Сохранённый отпечаток совпадает. Фактические транспорты Asterisk не проверялись.",
        )

    def notifications() -> None:
        channels = list(
            db.execute(
                select(
                    NotificationChannel.id,
                    NotificationChannel.last_ok_at,
                    NotificationChannel.last_error.is_not(None).label("failed"),
                ).where(NotificationChannel.enabled.is_(True))
            )
        )
        bad = [f"Канал #{r.id}" for r in channels if r.failed]
        add(
            "notifications",
            "notifications",
            "Доставка уведомлений",
            "warning" if bad else "unknown" if channels else "unused",
            "У сохранённого результата отправки есть ошибки; сообщения сейчас не отправлялись."
            if bad
            else "Каналы включены. Тест доставки не запускался, получатели и "
            "доступность сервера не подтверждены."
            if channels
            else "Каналы не настроены или выключены; уведомления за пределы "
            "портала не подтверждены.",
            bad,
        )

    def runtime() -> None:
        add(
            "database",
            "runtime",
            "Связь портала с базой",
            "pass",
            "Данные прочитаны. Репликация и восстановимость этим не проверены.",
        )
        for key in ("nodus", "nodus-agi", "asterisk"):
            st = diag_service.unit_status(key)
            status = (
                "unknown"
                if not st["available"]
                else "pass"
                if st.get("active") == "active"
                else "error"
            )
            add(
                "unit-" + key,
                "runtime",
                st["title"],
                status,
                "Служба запущена. Работоспособность звонков этим не подтверждается."
                if status == "pass"
                else "Служба не активна."
                if status == "error"
                else "Не удалось прочитать состояние systemd.",
            )

    def timezones() -> None:
        station_tz(db, strict=True)
        bad = []
        for row in db.scalars(select(Schedule)):
            try:
                if row.timezone:
                    ZoneInfo(row.timezone)
            except (ValueError, KeyError):
                bad.append(f"Расписание #{row.id}: неизвестный часовой пояс")
        add(
            "timezones",
            "time",
            "Часовые пояса",
            "error" if bad else "pass",
            "Проверены названия поясов станции и расписаний; часы ОС и "
            "синхронизация NTP не проверялись.",
            bad,
        )

    for code, area, title, fn in (
        ("runtime", "runtime", "Службы", runtime),
        ("timezones", "time", "Часовые пояса", timezones),
        ("numbers", "numbers", "Номера", numbers),
        ("directions", "directions", "Направления", directions),
        ("routing", "routing", "Маршруты", routing),
        ("destinations", "callflow", "Сценарии", destinations),
        ("provisioning", "provisioning", "Автонастройка", provisioning),
        ("tls", "tls", "HTTPS", tls),
        ("backups", "backups", "Копии", backups),
        ("disks", "disk", "Диски", disks),
        ("voices", "sounds", "Голосовой пакет", voices),
        ("apply", "apply", "Применение", apply),
        ("notifications", "notifications", "Уведомления", notifications),
    ):
        run(code, area, title, fn)
    if caller and dialled:

        def controlled() -> None:
            access = ns.check_call(db, caller, dialled)
            route = routing_service.resolve_outbound(db, caller, dialled)
            add(
                "control-rights",
                "directions",
                "Контрольный номер: права",
                "pass" if access["allowed"] else "warning",
                access["reason"],
            )
            internal = ns.in_any_range(db, dialled)
            assigned = callflow_service.number_owner(db, dialled) if internal else None
            add(
                "control-route",
                "routing",
                "Контрольный номер: назначение",
                "pass" if assigned or not internal and route["usable"] else "warning",
                "Номер назначен. Реальный вызов не выполнялся."
                if assigned
                else "Внутренний номер не назначен."
                if internal
                else "Внешний маршрут настроен. Реальный вызов не выполнялся."
                if route["usable"]
                else "Нет подходящего доступного маршрута или вызов запрещён правами.",
            )

        run("control", "directions", "Контрольный номер", controlled)
    counts = {s: sum(c["status"] == s for c in checks) for s in STATUSES}
    overall = next((s for s in STATUSES[:3] if counts[s]), "pass")
    return {
        "checked_at": now.isoformat(),
        "control": {"caller": caller, "dialled": dialled} if caller and dialled else None,
        "status": overall,
        "counts": counts,
        "checks": checks,
        "limits": [
            "Проверены настройки, сохранённые результаты и доступные локальные файлы.",
            "Звонки, регистрация, звук, NAT, оператор связи, отправка "
            "уведомлений и HA-переключение не проверялись.",
            "Копии не восстанавливались, настройки не применялись. Отчёт не "
            "является гарантией полной готовности АТС.",
        ],
    }
