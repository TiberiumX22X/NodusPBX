"""Контроль состояния станции: остановка служб и сбои фоновых задач → события.

Портал (nodus) и фоновая служба (nodus-agi) следят друг за другом и за Asterisk и keepalived:
если встанет одна из них, событие создаст другая. Служба считается остановленной, если systemd
знает её, она включена в автозапуск, но не работает два замера подряд (запас на перезапуск при
обновлении). «Зависла» фоновая служба — работает, но не отмечается дольше 3 минут. PostgreSQL
проверяется подключением: пока база недоступна, записать событие некуда, поэтому о простое
сообщается после восстановления.

Фоновые задачи: три ошибки подряд — событие «Задача не работает» с текстом ошибки; первый
успех его закрывает.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import subprocess  # noqa: S404
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from nodus import (
    apply_service,
    clock,
    events_service,
    firewall_service,
    ha,
    logwatch,
    os_service,
    transcribe_service,
)
from nodus import (
    asterisk_versions as av,
)
from nodus.models import Event, Extension, PhoneSeen, PsContact
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.health")

UNITS = {
    "provision": ("HTTP-автонастройка телефонов", "nodus-provision"),
    "nodus": ("Портал и API", "nodus"),
    "agi": ("Фоновая служба", "nodus-agi"),
    "asterisk": ("Asterisk", "asterisk"),
    "keepalived": ("Переключение узлов (keepalived)", "keepalived"),
}
TASKS = {
    "purge": "Чистка по срокам хранения",
    "transcribe": "Расшифровка записей",
    "notify": "Рассылка событий",
    "webhook": "Отправка уведомлений (webhook)",
    "resources": "Замер ресурсов служб",
    "ldap": "Справочник LDAP и 1С",
    "quality": "Качество связи",
    "trunks": "Проверка линий",
    "trace": "Трассировка SIP",
    "disk": "Контроль диска",
    "syslog": "Пересылка журнала на внешний syslog",
}
ACTIONS = {
    "apply-network": "Применение сетевых настроек Asterisk",
    "update": "Обновление станции",
    "rollback": "Откат версии",
    "restore": "Восстановление из копии",
    "ha-create": "Создание кластера",
    "ha-join": "Подключение к кластеру",
    "ha-start": "Запуск кластера",
    "ha-switchover": "Переключение узлов",
    "ha-follow": "Переход на новый главный узел",
    "ha-rejoin": "Возврат узла в кластер",
    "archive-mount": "Подключение архива",
    "archive-unmount": "Отключение архива",
    "tls-apply": "Установка сертификата",
    "service-restart": "Перезапуск службы",
    "reboot": "Перезагрузка станции",
    "os-network": "Смена сетевых настроек станции",
    "os-system": "Изменение системных настроек",
    "os-confirm": "Подтверждение настроек сети",
    "os-revert": "Откат настроек сети",
    "fw-apply": "Применение правил сетевой защиты",
    "fw-confirm": "Подтверждение правил сетевой защиты",
    "fw-revert": "Откат правил сетевой защиты",
    "fw-disable": "Выключение сетевой защиты",
    "cores-on": "Включение сбора дампов Asterisk",
    "cores-off": "Выключение сбора дампов Asterisk",
}
NOT_CONFIRMED = "Подтверждения не было"  # начало сообщения помощника при самостоятельном откате
TIME_BAD_POLLS = 30  # столько проверок (15 мин) часы не синхронизированы — событие
TIME_MAX_OFFSET = 5.0  # секунд расхождения
CRASH_QUIET_HOURS = 6  # столько часов без новых падений — событие закрывается
EXIT_RX = re.compile(r"Main process exited, code=(\w+), status=(\S+)")
LAG_BYTES = 64 * 1024 * 1024  # отставание резервной базы, байт
LAG_SECONDS = 120  # и секунд
PROMOTE_QUIET_HOURS = 24  # столько часов событие об автопереключении остаётся открытым
INTERVAL = 30  # секунд между проверками служб
DOWN_POLLS = 2  # столько замеров подряд служба должна быть остановлена
HUNG_SECONDS = 180  # фоновая служба не отмечалась дольше — зависла
TASK_FAIL_LIMIT = 3  # ошибок подряд до события
DB_STABLE_POLLS = 60  # столько замеров база работает без сбоев — событие о простое закрывается
ERR_MAX = 300

_bad: dict[str, int] = {}
_restarts: dict[str, int] = {}
_task_fails: dict[str, int] = {}
_db_down_since: list[Any] = [None]
_db_stable: list[int] = [0]


def _short(exc: BaseException) -> str:
    """Тип и первая строка ошибки без переносов; длина ограничена."""
    from nodus.support_report import scrub  # noqa: PLC0415 — как в отчёте: пароли вычищаются

    first = (str(exc).strip().splitlines() or [""])[0]
    return scrub(re.sub(r"\s+", " ", f"{type(exc).__name__}: {first}"))[:ERR_MAX]


# ---------- фоновые задачи ----------


def task_ok(engine: Engine, name: str) -> None:
    """Задача отработала: счётчик ошибок сбросить, событие закрыть."""
    if _task_fails.pop(name, 0) < TASK_FAIL_LIMIT:
        return
    try:
        with Session(engine) as db:
            events_service.resolve(db, "task_failed", name)
            db.commit()
    except Exception:
        log.debug("Не удалось закрыть событие задачи %s", name, exc_info=True)


def task_failed(engine: Engine, name: str, exc: BaseException) -> None:
    """Задача завершилась ошибкой: на третьей подряд открыть событие с текстом ошибки."""
    n = _task_fails[name] = _task_fails.get(name, 0) + 1
    if n < TASK_FAIL_LIMIT:
        return
    title = TASKS.get(name, name)
    try:
        with Session(engine) as db:
            events_service.emit(
                db, "tasks", "task_failed",
                f"Задача «{title}» не работает: {_short(exc)}",
                level="error", dedupe_key=name,
                details={"task": name, "error": _short(exc), "fails": n},
                recovery_managed=True,
            )  # fmt: skip
            db.commit()
    except Exception:
        log.debug("Не удалось записать событие задачи %s", name, exc_info=True)


# ---------- службы ----------


def unit_state(unit: str) -> dict[str, str] | None:
    """Состояние службы systemd; None — systemd недоступен или службы нет в системе."""
    systemctl = shutil.which("systemctl")
    if not systemctl:
        return None
    try:
        out = subprocess.run(  # noqa: S603
            [systemctl, "show", unit, "-p", "LoadState", "-p", "ActiveState", "-p", "SubState",
             "-p", "UnitFileState", "-p", "NRestarts", "-p", "ExecMainStatus", "-p", "Result"],
            capture_output=True, text=True, timeout=5, check=False,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return None
    data = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if data.get("LoadState") != "loaded":
        return None
    return data


def _expected(data: dict[str, str]) -> bool:
    """Служба должна работать: включена в автозапуск (или запущена сейчас)."""
    return data.get("UnitFileState", "").startswith("enabled") or data.get("ActiveState") in (
        "active", "activating", "reloading")  # fmt: skip


def service_states() -> dict[str, dict[str, Any]]:
    """Состояние каждой службы для светофора: ok / down / absent и подпись."""
    out: dict[str, dict[str, Any]] = {}
    for key, (title, unit) in UNITS.items():
        data = unit_state(unit)
        if data is None or not _expected(data):
            out[key] = {"title": title, "state": "absent", "detail": ""}
            continue
        active = data.get("ActiveState") == "active"
        out[key] = {
            "title": title, "state": "ok" if active else "down",
            "detail": data.get("ActiveState", ""), "restarts": int(data.get("NRestarts") or 0),
            "exit": data.get("ExecMainStatus", ""), "result": data.get("Result", ""),
        }  # fmt: skip
    return out


def last_exit_reason(unit: str) -> str:
    """Как завершилась служба в последний раз по журналу systemd, например «killed, 11/SEGV»."""
    journalctl = shutil.which("journalctl")
    if not journalctl:
        return ""
    try:
        out = subprocess.run(  # noqa: S603
            [journalctl, "-u", f"{unit}.service", "-n", "300", "--no-pager", "-o", "cat"],
            capture_output=True, text=True, timeout=8, check=False,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    found = EXIT_RX.findall(out)
    return f"{found[-1][0]}, {found[-1][1]}" if found else ""


def _watch_restarts(db: Session, key: str, st: dict[str, Any]) -> None:
    """Число автоматических перезапусков выросло — служба упала и поднята systemd."""
    now = int(st.get("restarts") or 0)
    before = _restarts.get(key)
    _restarts[key] = now
    title = str(st["title"])
    if before is not None and now > before:
        reason = last_exit_reason(UNITS[key][1])
        events_service.emit(
            db, "services", "service_crashed",
            f"Служба «{title}» упала и перезапущена"
            f"{f' ({reason})' if reason else ''}; перезапусков подряд: {now}",
            level="error", dedupe_key=key,
            details={"service": key, "restarts": now, "reason": reason},
        )  # fmt: skip
        return
    open_ev = db.scalar(
        select(Event).where(
            Event.code == "service_crashed", Event.dedupe_key == key, Event.resolved_at.is_(None)
        )
    )
    quiet = timedelta(hours=CRASH_QUIET_HOURS)
    if open_ev is not None and clock.utcnow() - open_ev.last_at > quiet:
        events_service.resolve(db, "service_crashed", key)


def check_services(db: Session, me: str) -> None:
    states = service_states()
    for key, st in states.items():
        if key == me:
            continue
        title = str(st["title"])
        if st["state"] == "down":
            _bad[key] = _bad.get(key, 0) + 1
            if _bad[key] >= DOWN_POLLS:
                events_service.emit(
                    db, "services", "service_down",
                    f"Служба «{title}» остановлена (состояние: {st['detail']}, "
                    f"код завершения {st['exit'] or '—'})",
                    level="error", dedupe_key=key,
                    details={"service": key, "state": st["detail"], "exit": st["exit"],
                             "result": st["result"]},
                    recovery_managed=True,
                )  # fmt: skip
            continue
        _bad.pop(key, None)
        if st["state"] == "ok":
            events_service.resolve(db, "service_down", key)
            _watch_restarts(db, key, st)
    # Фоновая служба работает, но не отмечается: зависла.
    if me != "agi" and states.get("agi", {}).get("state") == "ok":
        age = transcribe_service.agi_seconds(db)
        if age is not None and age > HUNG_SECONDS:
            events_service.emit(
                db, "services", "service_hung",
                f"Фоновая служба не отвечает уже {age // 60} мин (процесс работает)",
                level="error", dedupe_key="agi", details={"seconds": age},
                recovery_managed=True,
            )  # fmt: skip
        else:
            events_service.resolve(db, "service_hung", "agi")


def _emit_once(
    db: Session, code: str, key: str, title: str, stamp: Any, level: str, details: dict[str, Any]
) -> None:
    """Событие по итогу одной операции: тот же итог (stamp) второй раз не считается."""
    open_ev = db.scalar(select(Event).where(
        Event.code == code, Event.dedupe_key == key, Event.resolved_at.is_(None)))  # fmt: skip
    if open_ev is not None and (open_ev.details or {}).get("stamp") == stamp:
        return
    events_service.emit(db, "apply", code, title, level=level, dedupe_key=key,
                        details={**details, "stamp": stamp})  # fmt: skip


def check_helper(db: Session) -> None:
    """Итог последней операции помощника и самостоятельные откаты сети и защиты."""
    job = apply_service.job()
    action = str(job.get("action") or "")
    name = ACTIONS.get(action, f"Операция «{action}»" if action else "Операция помощника")
    if job["state"] == "failed" and action:
        msg = str(job.get("message") or "причина не указана")[:200]
        _emit_once(db, "apply_failed", action, f"{name} не выполнена: {msg}", job.get("at"),
                   "error", {"action": action, "message": msg})  # fmt: skip
    elif job["state"] == "ok" and action:
        events_service.resolve(db, "apply_failed", action)
    for code, st, rolled, failed in (
        (
            "fw",
            firewall_service.helper_state(),
            "Изменение сетевой защиты",
            "Не удалось применить правила сетевой защиты",
        ),
        (
            "net",
            os_service.netchange() or {},
            "Изменение настроек сети",
            "Не удалось сменить сеть станции",
        ),
        (
            "ast",
            av.switch_state(),
            "Переключение версии Asterisk",
            "Не удалось включить новую версию Asterisk",
        ),
    ):
        state = st.get("state")
        if state in ("rolled_back", "failed"):
            stamp = st.get("rolled_back_at") or st.get("at") or st.get("message")
            msg = str(st.get("message") or "")[:200]
            if state == "failed":
                _emit_once(db, f"{code}_failed", "", f"{failed}: {msg}", stamp, "error",
                           {"message": msg})  # fmt: skip
            elif msg.startswith(NOT_CONFIRMED):
                _emit_once(db, f"{code}_rolled_back", "",
                           f"{rolled} не подтверждено вовремя и возвращено автоматически",
                           stamp, "warning", {"message": msg})  # fmt: skip
        elif state in ("confirmed", "disabled", "pending"):
            events_service.resolve(db, f"{code}_failed")
            events_service.resolve(db, f"{code}_rolled_back")
    if get_setting(db, "firewall.enabled") and not firewall_service.nft_present():
        events_service.emit(
            db, "apply", "fw_no_nft",
            "Сетевая защита включена, но на станции нет nftables: правила не действуют",
            level="error",
            recovery_managed=True,
        )  # fmt: skip
    else:
        events_service.resolve(db, "fw_no_nft")


def check_ast_wait(db: Session) -> None:
    """Переключение версии Asterisk, которое ждёт окончания разговоров."""
    res = av.wait_tick(db)
    if res == "expired":
        events_service.emit(db, "apply", "ast_wait_expired",
                            "Версия Asterisk не включена: за 30 минут разговоры не закончились",
                            level="warning", recovery_managed=True)  # fmt: skip
    elif res.startswith("failed:"):
        events_service.emit(
            db,
            "apply",
            "ast_wait_expired",
            f"Версия Asterisk не включена: {res[7:][:150]}",
            level="warning",
            recovery_managed=True,
        )
    elif res == "started":
        events_service.resolve(db, "ast_wait_expired")


def check_transcribe(db: Session) -> None:
    reason = transcribe_service.not_ready_reason(db)
    if reason:
        events_service.emit(
            db,
            "transcribe",
            "transcribe_not_ready",
            f"Расшифровка включена, но не работает: {reason}",
            level="warning",
            recovery_managed=True,
        )
    else:
        events_service.resolve(db, "transcribe_not_ready")


_reg_hist: list[tuple[float, int]] = []  # (время, сколько телефонов зарегистрировано)
HIST_SECONDS = 300
MIN_PHONES_FOR_DROP = 5
_peer_bad = [0]
HA_RESOLVED_WHEN_HEALTHY = ("ha_yield", "ha_split", "ha_fault", "ha_split_peer")


def check_cluster(db: Session) -> None:
    """Пара узлов (на главном): нет связи с соседом, резервная база не получает или отстаёт.
    Когда пара снова здорова, закрываются прежние события кластера, которые пишет nodus-ha."""
    st = ha.read_status()
    if st is None or st.get("stale") or st.get("local") != "primary":
        return
    peer = st.get("peer")
    if peer is None:
        _peer_bad[0] += 1
        if _peer_bad[0] >= DOWN_POLLS:
            events_service.emit(
                db, "ha", "ha_peer_lost",
                f"Нет связи с соседним узлом {st.get('peer_address', '')}: резерва сейчас нет",
                level="error", details={"peer_address": st.get("peer_address")},
                recovery_managed=True,
            )  # fmt: skip
        return
    _peer_bad[0] = 0
    events_service.resolve(db, "ha_peer_lost")
    if peer != "standby":
        return
    rows = st.get("replication") or []
    streaming = [r for r in rows if r.get("state") == "streaming"]
    lag_b = max((float(r.get("lag_bytes") or 0) for r in streaming), default=0.0)
    lag_s = max((float(r.get("replay_lag_s") or 0) for r in streaming), default=0.0)
    if not streaming:
        events_service.emit(
            db,
            "ha",
            "ha_replication_lag",
            "Резервная база не получает изменения: репликация не работает",
            level="error",
            recovery_managed=True,
        )
    elif lag_b > LAG_BYTES or lag_s > LAG_SECONDS:
        events_service.emit(
            db, "ha", "ha_replication_lag",
            f"Резервная база отстаёт: {int(lag_b) >> 20} МБ, {int(lag_s)} с", level="warning",
            details={"bytes": int(lag_b), "seconds": int(lag_s)},
            recovery_managed=True,
        )  # fmt: skip
    else:
        events_service.resolve(db, "ha_replication_lag")
        if not st.get("fenced"):
            for code in HA_RESOLVED_WHEN_HEALTHY:
                events_service.resolve(db, code)
    if st.get("watch") is not False:
        events_service.resolve(db, "ha_watch")
    quiet = timedelta(hours=PROMOTE_QUIET_HOURS)
    old = db.scalar(select(Event).where(Event.code == "ha_promote", Event.resolved_at.is_(None)))
    if old is not None and clock.utcnow() - old.last_at > quiet:
        events_service.resolve(db, "ha_promote")


def check_phones(db: Session) -> None:
    """Телефоны: массовая потеря регистрации и телефон, который давно не отвечает.

    Метка «был в сети» пишется для каждого зарегистрированного добавочного; событие по одному
    телефону — только если он уже бывал в сети (иначе ненастроенные номера шумели бы вечно)."""
    now = clock.utcnow()
    ts = int(now.timestamp())
    online_numbers = {
        e
        for (e,) in db.execute(select(PsContact.endpoint).where(PsContact.expiration_time > ts))
        if e
    }
    ext = {e.number: e.id for e in db.scalars(select(Extension).where(
        Extension.is_deleted.is_(False), Extension.status == "active"))}  # fmt: skip
    online_ids = [ext[n] for n in online_numbers if n in ext]
    if online_ids:
        stmt = pg_insert(PhoneSeen).values(
            [{"extension_id": i, "seen_at": now} for i in online_ids]
        )
        db.execute(
            stmt.on_conflict_do_update(
                index_elements=[PhoneSeen.extension_id], set_={"seen_at": stmt.excluded.seen_at}
            )
        )

    # массовая потеря: сравнение с самым большим числом регистраций за последние 5 минут
    count = len(online_ids)
    mono = now.timestamp()
    _reg_hist.append((mono, count))
    del _reg_hist[: max(0, len(_reg_hist) - 2 * HIST_SECONDS // INTERVAL)]
    drop = int(get_setting(db, "monitoring.phones_drop_percent"))
    mass = db.scalar(
        select(Event).where(Event.code == "phones_mass_drop",
                            or_(Event.resolved_at.is_(None), Event.suppressed.is_(True)))
    )
    if drop > 0:
        peak = max((n for t, n in _reg_hist if mono - t <= HIST_SECONDS), default=0)
        if mass is None and peak >= MIN_PHONES_FOR_DROP and count <= peak * (100 - drop) / 100:
            mass = events_service.emit(
                db, "phones", "phones_mass_drop",
                f"Пропала регистрация у {peak - count} из {peak} телефонов за 5 минут "
                "(похоже на сбой сети, коммутатора или питания)",
                level="error", details={"peak": peak, "now": count},
                recovery_managed=True,
            )  # fmt: skip
        elif mass is not None:
            was = int((mass.details or {}).get("peak") or 0)
            if count >= was * 0.9:
                events_service.resolve(db, "phones_mass_drop")
                mass = None
    # один телефон давно не отвечает
    minutes = int(get_setting(db, "monitoring.phone_offline_minutes"))
    if minutes <= 0:
        return
    limit = now - timedelta(minutes=minutes)
    for number in ext:
        if number in online_numbers:
            events_service.resolve(db, "phone_offline", number)
    if mass is not None:  # при массовой потере отдельные события не нужны
        return
    rows = db.execute(
        select(Extension.number, Extension.name, PhoneSeen.seen_at)
        .join(PhoneSeen, PhoneSeen.extension_id == Extension.id)
        .where(Extension.is_deleted.is_(False), Extension.status == "active",
               PhoneSeen.seen_at < limit)
    ).all()  # fmt: skip
    for number, name, seen in rows:
        if number in online_numbers:
            continue
        hours = int((now - seen).total_seconds() // 3600)
        events_service.emit(
            db, "phones", "phone_offline",
            f"Телефон {number} ({name}) не отвечает уже "
            f"{f'{hours} ч' if hours else f'{int((now - seen).total_seconds() // 60)} мин'}",
            level="warning", dedupe_key=number,
            details={"number": number, "seen_at": seen.isoformat()},
            recovery_managed=True,
        )  # fmt: skip


_time_bad = [0]


def check_time(db: Session) -> None:
    """Часы станции: синхронизация включена и расхождение небольшое (важно для сертификатов,
    кодов второго фактора, записей и журнала)."""
    td = os_service.timedate()
    if not td.get("known"):
        return
    reason = ""
    if not td["ntp_enabled"]:
        reason = "синхронизация времени выключена"
    elif not td["synchronized"]:
        _time_bad[0] += 1
        if _time_bad[0] >= TIME_BAD_POLLS:
            reason = "часы не синхронизируются с сервером времени более 15 минут"
    else:
        _time_bad[0] = 0
        off = os_service.clock_offset()
        if off is not None and off > TIME_MAX_OFFSET:
            reason = f"часы расходятся с эталоном на {off:.0f} с"
    if reason:
        events_service.emit(db, "system", "time_unsynced", f"Время станции: {reason}",
                            level="warning", recovery_managed=True)  # fmt: skip
    else:
        events_service.resolve(db, "time_unsynced")


def check_database(engine: Engine) -> bool:
    """Подключение к PostgreSQL. После сбоя пишет событие о простое, при долгой стабильности
    закрывает его. Возвращает True, если база доступна."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        _db_stable[0] = 0
        if _db_down_since[0] is None:
            _db_down_since[0] = clock.utcnow()
            log.error("PostgreSQL недоступен")
        return False
    if _db_down_since[0] is not None:
        since, _db_down_since[0] = _db_down_since[0], None
        secs = int((clock.utcnow() - since).total_seconds())
        with Session(engine) as db:
            events_service.emit(
                db, "services", "database_outage",
                f"PostgreSQL был недоступен около {max(secs // 60, 1)} мин и снова работает",
                level="error", dedupe_key="postgres",
                details={"since": since.isoformat(), "seconds": secs},
            )  # fmt: skip
            db.commit()
        _db_stable[0] = 0
        return True
    _db_stable[0] += 1
    if _db_stable[0] == DB_STABLE_POLLS:
        with Session(engine) as db:
            events_service.resolve(db, "database_outage", "postgres")
            db.commit()
    return True


GROUPS = {
    "services": (
        "Службы",
        (
            "service_down",
            "service_hung",
            "service_crashed",
            "database_outage",
            "task_failed",
            "apply_failed",
            "unexpected_reboot",
            "ast_failed",
            "ast_rolled_back",
        ),
        "events",
    ),
    "backup": ("Резервная копия", ("backup_failed",), "backups"),
    "disk": (
        "Диск",
        ("disk_full", "disk_unavailable", "autoclean_stuck", "logs_big"),
        "maintenance",
    ),
    "cert": ("Сертификат", ("tls_expiring",), "maintenance"),
    "protect": (
        "Защита",
        (
            "fw_rolled_back",
            "fw_failed",
            "fw_no_nft",
            "net_rolled_back",
            "net_failed",
            "login_burst",
            "admin_new_network",
        ),
        "netsec",
    ),
    "time": ("Время", ("time_unsynced",), "maintenance"),
    "phones": ("Телефоны", ("phones_mass_drop", "phone_offline"), "monitor"),
    "cluster": (
        "Кластер",
        (
            "ha_peer_lost",
            "ha_promote",
            "ha_replication_lag",
            "ha_yield",
            "ha_split",
            "ha_fault",
            "ha_split_peer",
            "ha_watch",
        ),
        "nodes",
    ),
}
LEVEL_RANK = {"ok": 0, "off": 0, "info": 1, "warning": 2, "error": 3}


def _worst(levels: list[str]) -> str:
    return max(levels, key=lambda lv: LEVEL_RANK.get(lv, 0), default="ok")


def overview(db: Session) -> dict[str, Any]:
    """Светофор состояния станции: по группам уровень (ok / off / warning / error) и пояснение."""
    from nodus import backup_service  # noqa: PLC0415

    open_ev = list(db.scalars(select(Event).where(Event.resolved_at.is_(None))))
    by_code: dict[str, list[Event]] = {}
    for e in open_ev:
        by_code.setdefault(e.code, []).append(e)
    items: list[dict[str, Any]] = []
    for key, (title, codes, link) in GROUPS.items():
        evs = [e for c in codes for e in by_code.get(c, [])]
        level = _worst([e.level for e in evs])
        more = f" (и ещё {len(evs) - 2})" if len(evs) > 2 else ""
        text = "; ".join(e.title for e in evs[:2]) + more
        items.append({"key": key, "title": title, "level": level, "text": text, "link": link})
    by_key = {i["key"]: i for i in items}
    # Службы: живое состояние.
    live = service_states()
    for st in live.values():
        if st["state"] == "down":
            by_key["services"]["level"] = "error"
            if not by_key["services"]["text"]:
                by_key["services"]["text"] = f"Служба «{st['title']}» не работает"
    if not by_key["services"]["text"]:
        by_key["services"]["text"] = "Все службы работают"
    crashes = {k: v["restarts"] for k, v in live.items() if v.get("restarts")}
    if crashes and by_key["services"]["level"] == "ok":
        by_key["services"]["text"] += "; были автоматические перезапуски: " + ", ".join(
            f"{live[k]['title']} — {n}" for k, n in crashes.items())  # fmt: skip
    # Копия.
    b = by_key["backup"]
    if not get_setting(db, "backup.enabled"):
        b.update(level="off", text="Автоматическая копия выключена")
    elif b["level"] == "ok":
        autos = [i for i in backup_service.listing(db) if i["kind"] == "auto"]
        if not autos:
            b.update(level="warning", text="Автоматических копий ещё нет")
        else:
            age = clock.utcnow() - datetime.fromisoformat(autos[0]["created_at"])
            days = age.days
            if days >= 3:
                b.update(level="warning", text=f"Последней копии {days} дн.")
            else:
                b["text"] = "Последняя копия сделана " + (
                    "сегодня" if days == 0 else f"{days} дн. назад")  # fmt: skip
    # Остальные группы без событий.
    if not by_key["disk"]["text"]:
        by_key["disk"]["text"] = "Места достаточно"
    if not by_key["cert"]["text"]:
        by_key["cert"]["text"] = "Срок действия в порядке"
    p = by_key["protect"]
    if not p["text"]:
        if get_setting(db, "firewall.enabled"):
            p["text"] = "Сетевая защита включена"
        else:
            p.update(level="off", text="Сетевая защита выключена")
    if not by_key["time"]["text"]:
        by_key["time"]["text"] = "Часы в порядке"
    c = by_key["cluster"]
    if not c["text"]:
        if os.path.exists("/etc/nodus/ha.conf"):
            c["text"] = "Пара узлов работает"
        else:
            c.update(level="off", text="Один узел, кластер не настроен")
    # События.
    unack = [e for e in open_ev if e.acknowledged_at is None]
    ev_level = _worst([e.level for e in unack])
    items.append(
        {
            "key": "events",
            "title": "События",
            "level": ev_level,
            "link": "events",
            "text": f"Открытых: {len(unack)}" if unack else "Открытых событий нет",
        }
    )
    return {"level": _worst([i["level"] for i in items]), "items": items,
            "open": len(unack)}  # fmt: skip


def cycle(engine: Engine, me: str) -> None:
    if not check_database(engine):
        return
    with Session(engine) as db:
        if me == "agi":
            transcribe_service.agi_beat(db)
        check_services(db, me)
        checks = (
            check_helper,
            check_ast_wait,
            check_transcribe,
            check_time,
            check_cluster,
            check_phones,
            logwatch.check_logins,
            logwatch.check_boot,
            logwatch.check_logs,
        )
        for extra in checks if me == "agi" else ():
            try:
                extra(db)
            except Exception:
                db.rollback()
                log.exception("Ошибка проверки %s", extra.__name__)
        db.commit()


async def watch(engine: Engine, me: str) -> None:
    """Каждые 30 с: проверка служб и базы. Ошибки самой проверки только в журнал."""
    await asyncio.sleep(20)
    while True:
        try:
            await asyncio.to_thread(cycle, engine, me)
        except Exception:
            log.exception("Ошибка контроля служб")
        await asyncio.sleep(INTERVAL)
