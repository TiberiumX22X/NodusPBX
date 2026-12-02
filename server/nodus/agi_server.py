"""FastAGI-служба: Asterisk спрашивает здесь, что делать с вызовом.

Диалплан вызывает AGI по сети (agi://127.0.0.1:порт/маршрут,аргументы); служба считает план
вызова по данным БД и возвращает его переменными канала NODUS_*. Слушает только 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from nodus import antifraud_service as af
from nodus import callplan as cp
from nodus import cdr_service as cdrs
from nodus import (
    clock,
    conference_service,
    disk_service,
    events_service,
    health_service,
    ldap_service,
    maintenance_service,
    media_service,
    notify_service,
    onec_service,
    paging_service,
    quality_service,
    queue_report_service,
    recording_policy,
    resource_service,
    sipguard_service,
    sound_pack,
    stale_calls,
    syslog_service,
    transcribe_service,
    voicemail_service,
    webhook_service,
)
from nodus.audit import write_audit
from nodus.db import make_engine
from nodus.models import Cdr, Extension, Setting, Trunk
from nodus.settings_store import get_setting
from nodus.trunk_probe import probe

log = logging.getLogger("nodus.agi")
SAFE = re.compile(r'["\\\r\n]')


UNALLOCATED = cp.UNALLOCATED


def plan_vars(plan: dict[str, Any]) -> dict[str, str]:
    """Переменные канала, по которым диалплан исполняет план."""
    v = {
        "NODUS_ACTION": plan["action"],
        "NODUS_REASON": plan.get("reason", ""),
        "NODUS_STEPS": str(len(plan.get("steps", []))),
        "NODUS_CAUSE": "1" if plan.get("reason") in UNALLOCATED else "21",
        "NODUS_MARK": "1" if plan.get("mark") else "0",
        "NODUS_ATTEMPT": str(plan.get("attempt_id", "")),
        "NODUS_GROUP": str(plan.get("group_id", "")),
        "NODUS_MSG": plan.get("msg", ""),
        "NODUS_MSG_BUSY": plan.get("msg_busy", ""),
    }
    for key in (
        "no_answer",
        "unavailable",
        "queue_welcome",
        "queue_timeout",
        "conf_pin",
        "conf_invalid_pin",
        "vm_beep",
    ):
        v["NODUS_MSG_" + key.upper()] = plan.get("msg_" + key, "")
    for i, step in enumerate(plan.get("steps", []), start=1):
        v[f"NODUS_T{i}"] = "&".join(step["targets"])
        v[f"NODUS_TO{i}"] = str(step["timeout"])
        if step.get("when"):
            v[f"NODUS_W{i}"] = step["when"]
    v["NODUS_TRY"] = str(plan.get("attempt", 0))
    v.update(voicemail_service.vm_vars(plan))
    queue = plan.get("queue")
    if queue:
        v.update(NODUS_QUEUE=queue["name"], NODUS_QWAIT=str(queue["max_wait"]))
    ivr = plan.get("ivr")
    if ivr:
        v.update(NODUS_IVR=str(ivr["id"]), NODUS_IVR_SOUND=ivr["sound"],
                 NODUS_IVR_WAIT=str(ivr["wait"]), NODUS_IVR_LEN=str(ivr["len"]))  # fmt: skip
    room = plan.get("room")
    if room:
        v.update(NODUS_ROOM=room["number"], NODUS_PIN=room["pin"], NODUS_MAX=str(room["max"]),
                 NODUS_MODPIN=room["modpin"], NODUS_PROFILE=room["profile"])  # fmt: skip
    return v


def _arg(args: list[str], i: int, default: str = "") -> str:
    return args[i] if len(args) > i else default


def _int(value: str, default: int = 0) -> int:
    return int(value) if value.strip().lstrip("-").isdigit() else default


def _log_call(db: Session, plan: dict[str, Any], uniqueid: str, caller: str, callee: str) -> dict:
    """Строка журнала звонков и путь записи; значения уходят в переменные канала."""
    rejected = plan["action"] == "reject"
    cdr = cdrs.start_call(
        db,
        uniqueid=uniqueid,
        direction=plan.get("direction", "internal"),
        caller=caller,
        callee=callee,
        trunk_id=plan.get("trunk_id"),
        suspicious=bool(plan.get("mark")),
        rejected_reason=plan.get("reason") if rejected else None,
        forwarded=None if rejected else cdrs.forward_info(plan, callee),
    )
    rec = ""
    if rejected:
        pass
    elif plan["action"] == "conference":
        # конференцию пишет сам ConfBridge целиком; файл задаёт тот, кто вошёл первым
        room = plan.get("room") or {}
        from nodus.conference_planner import track_phone

        track_phone(db, cdr, room["id"])
        if room.get("record") and not conference_service.is_active(room["number"]):
            rec = cdrs.recording_path(db, cdr)
    elif recording_policy.should_record(db, plan, caller, callee):
        rec = cdrs.recording_path(db, cdr)
    webhook_service.enqueue(db, "started", cdr)
    return {"NODUS_CDR": str(cdr.id), "NODUS_REC": rec}


def transfer_caller(db: Session, transferer_channel: str) -> dict[str, str] | None:
    """Номер и имя переводящего, если включён показ номера переводящего (настройка
    transfer.callerid_mode) и перевод вслепую сделал добавочный этой станции."""
    if not transferer_channel.strip():
        return None
    if get_setting(db, "transfer.callerid_mode") != "transferrer":
        return None
    number = cdrs.peer_name(transferer_channel)
    ext = db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )
    return {"number": ext.number, "name": ext.name} if ext else None


def _lang(db: Session) -> dict[str, str]:
    """Язык подсказок вызова: ставится, только если русский пакет загружен."""
    try:
        if sound_pack.language(db) == sound_pack.LANG and sound_pack.has_files(db):
            return {"NODUS_LANG": sound_pack.LANG}
    except Exception:  # noqa: BLE001 - подсказки не должны ломать звонок
        log.warning("Язык подсказок не определён", exc_info=True)
    return {}


def _limits(db: Session, caller: str | None = None) -> dict[str, str]:
    """Предел длительности вызова (защита от «зависших» звонков), 0 — без предела."""
    from nodus.numbering_service import effective_max_duration

    return {"NODUS_MAXDUR": str(effective_max_duration(db, caller))}


def handle_route(db: Session, route: str, args: list[str]) -> dict[str, str]:
    """Один запрос Asterisk. Возвращает переменные для канала."""
    if route == "internal":
        caller, dialled = args[0], args[1]
        shown = transfer_caller(db, _arg(args, 3))  # перевод вслепую: кто переводит
        if shown:
            caller = shown["number"]
        plan = cp.plan_internal(db, caller, dialled)
        conference_service.apply_moderator(db, plan, caller)
        media_service.attach_messages(db, plan, internal_caller=True)
        extra = _log_call(db, plan, _arg(args, 2), caller, dialled)
        db.commit()
        cid = {"NODUS_CID_NUM": shown["number"], "NODUS_CID_NAME": shown["name"]} if shown else {}
        return {**plan_vars(plan), **extra, **_limits(db, caller), **_lang(db), **cid}
    if route == "incoming":
        trunk = int(args[0]) if args[0].isdigit() else None
        plan = cp.plan_incoming(db, trunk, args[1], args[2])
        plan["trunk_id"] = trunk
        media_service.attach_messages(db, plan, internal_caller=False)
        extra = _log_call(db, plan, _arg(args, 3), args[1], args[2])
        db.commit()
        return {**plan_vars(plan), **extra, **_limits(db), **_lang(db)}
    if route == "hangup":
        # attempt, billsec, cdr, duration, dialstatus, answered_by (запись — в _register_later)
        if _arg(args, 0).isdigit():
            af.on_hangup(db, int(args[0]), _int(_arg(args, 1)))
        if _arg(args, 2).isdigit():
            done = cdrs.finish_call(
                db,
                int(args[2]),
                duration=_int(_arg(args, 3)),
                billsec=_int(_arg(args, 1)),
                dialstatus=_arg(args, 4),
                answered_by=_arg(args, 5),
                joined=bool(_arg(args, 7)),
            )
            if done is not None:
                quality_service.store(db, done.id, _arg(args, 8))
                webhook_service.enqueue(db, "ended", done)
        db.commit()
        return {}
    if route == "ivr":  # меню, цифры, номер попытки
        plan = cp.plan_ivr_choice(db, _int(_arg(args, 0)), _arg(args, 1), _int(_arg(args, 2)))
        db.commit()
        v = plan_vars(plan)
        for keep in ("NODUS_ATTEMPT", "NODUS_MARK"):  # учёт антифрода остаётся от первого плана
            v.pop(keep)
        return v
    if route == "confcheck":
        from nodus.conference_planner import check_join
        from nodus.sound_library import CONF, choices, selected

        result = check_join(db, _int(_arg(args, 0)))
        assigned = choices(db)
        for key in CONF:
            result["NODUS_CF_" + key.upper()] = selected(db, "conf." + key, assigned) or ""
        return result
    if route == "ringanswer":  # на звонок ответил телефон: номер записи и его канал
        cdr = db.get(Cdr, int(args[0])) if _arg(args, 0).isdigit() else None
        if cdr is not None and cdr.ended_at is None:
            cdr.answered_at = cdr.answered_at or clock.utcnow()
            by = cdrs.peer_name(_arg(args, 1))[:64]
            webhook_service.enqueue(db, "answered", cdr, answered_by=by)
        db.commit()
        return {}
    if route == "voicemail":  # ящик, файл, номер и имя звонящего
        m = voicemail_service.register(db, _arg(args, 0), _arg(args, 1), _arg(args, 2),
                                       _arg(args, 3))  # fmt: skip
        db.commit()
        log.info("Голосовая почта %s: %s", _arg(args, 0), "сохранено" if m else "пусто")
        return {}
    if route == "answered":
        if args[0].isdigit():
            cp.mark_answered(db, int(args[0]), cdrs.peer_name(args[1]))
            db.commit()
        return {}
    if route == "selftest":  # пробный вызов после смены версии Asterisk: AGI и база отвечают
        db.execute(text("select 1"))
        return {"NODUS_SELFTEST": "ok"}
    return plan_vars({"action": "reject", "reason": f"Неизвестный запрос {route}"})


async def _read_env(reader: asyncio.StreamReader) -> dict[str, str]:
    env: dict[str, str] = {}
    while True:
        line = (await reader.readline()).decode("utf-8", "replace").strip()
        if not line:
            return env
        key, _, value = line.partition(":")
        env[key.strip()] = value.strip()


def _args(env: dict[str, str]) -> list[str]:
    n = [int(k.rsplit("_", 1)[1]) for k in env if re.fullmatch(r"agi_arg_\d+", k)]
    return [env[f"agi_arg_{i}"] for i in range(1, max(n, default=0) + 1)]


def _route(env: dict[str, str]) -> str:
    script = env.get("agi_network_script") or env.get("agi_request", "").rsplit("/", 1)[-1]
    return script.split("?", 1)[0].strip("/")


CONF_STALL = 20  # конференция: файл «не растёт» столько секунд подряд, значит она закончилась
CONF_MAX_WAIT = 12 * 3600


async def _register_later(
    engine: Engine, cdr_id: int, path: str, *, conference: bool = False
) -> None:
    """Ждёт, пока Asterisk закроет файл записи (размер перестал расти), и заносит её в БД.

    Запись конференции пишет ConfBridge: тот, кто вошёл первым, мог уйти раньше конца, поэтому
    ждём дольше и считаем файл готовым, когда он не растёт CONF_STALL секунд подряд.
    """
    need = CONF_STALL if conference else 1
    limit = CONF_MAX_WAIT if conference else 40
    last, still = -1, 0
    for _ in range(limit):
        await asyncio.sleep(1)
        try:
            size = os.path.getsize(path)
        except OSError:
            if last < 0:
                continue  # файла ещё нет
            return
        still = still + 1 if size == last and size > 0 else 0
        if still >= need:
            break
        last = size
    else:
        return

    def work() -> None:
        with Session(engine) as db:
            try:
                cdrs.register_recording(db, cdr_id, path)
            except Exception:
                db.rollback()
                log.exception("Не удалось занести запись %s", path)

    await asyncio.to_thread(work)


def make_handler(engine: Engine):
    def work(route: str, args: list[str]) -> dict[str, str]:
        with Session(engine) as db:
            try:
                return handle_route(db, route, args)
            except Exception:
                db.rollback()
                log.exception("Ошибка обработки %s %s", route, args)
                return plan_vars({"action": "reject", "reason": "Ошибка службы NodusPBX"})

    async def handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            env = await _read_env(reader)
            route, args = _route(env), _args(env)
            result = await asyncio.to_thread(work, route, args)
            if route == "hangup" and _arg(args, 2).isdigit() and _arg(args, 6):
                asyncio.create_task(
                    _register_later(engine, int(args[2]), args[6], conference=bool(_arg(args, 7)))
                )
            for name, value in result.items():
                writer.write(f'SET VARIABLE {name} "{SAFE.sub(" ", value)}"\n'.encode())
                await writer.drain()
                await reader.readline()  # ответ «200 result=1»
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    return handler


async def _purge_loop(engine: Engine, every: int = 3600) -> None:
    """Раз в час: удалить записи и строки журнала, у которых вышел срок хранения."""
    await asyncio.sleep(60)
    while True:

        def work() -> None:
            with Session(engine) as db:
                try:
                    out = cdrs.purge(db)
                    if out["files"] or out["calls"]:
                        log.info("Чистка по срокам хранения: %s", out)
                    health_service.task_ok(engine, "purge")
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка чистки по срокам хранения")
                    health_service.task_failed(engine, "purge", exc)

        await asyncio.to_thread(work)
        await asyncio.sleep(every)


async def _sync_loop(engine: Engine) -> None:
    """Копирование записей на второй узел (только если настроены два узла)."""
    from nodus import recsync
    from nodus.ha import HaConfig, read_env

    await asyncio.sleep(30)
    fails = 0
    while True:
        every = 60

        def work() -> int:
            nonlocal fails
            with Session(engine) as db:
                seconds = int(get_setting(db, "recordings.sync_seconds"))
                if seconds <= 0 or not os.path.exists("/etc/nodus/ha.conf"):
                    return 60
                conf = HaConfig.load()
                run = recsync.real_runner(read_env().get("NODUS_RSYNC_PASSWORD", ""))
                out = recsync.cycle(db, conf.peer_address, run)
                fails = 0 if out["ok"] else fails + 1
                if fails == 3:
                    log.error("Копирование записей не удаётся 3 раза подряд: %s", out.get("error"))
                    events_service.emit(
                        db,
                        "recordings",
                        "recsync_failed",
                        "Записи не копируются на второй узел 3 раза подряд",
                        level="error",
                        details={"error": str(out.get("error"))[:300]},
                        recovery_managed=True,
                    )
                elif fails == 0:
                    events_service.resolve(db, "recsync_failed")
                db.commit()
                return seconds

        try:
            every = await asyncio.to_thread(work)
        except Exception:
            log.exception("Ошибка копирования записей")
        await asyncio.sleep(every)


async def _archive_loop(engine: Engine) -> None:
    """Внешний архив (archive.enabled, по умолчанию выключен): записи и копии на хранилище."""
    from nodus import archive_service as arc

    await asyncio.sleep(90)
    fails = 0
    while True:

        def work() -> int:
            nonlocal fails
            with Session(engine) as db:
                seconds = max(60, int(get_setting(db, "archive.sync_seconds")))
                from nodus import tls_service

                tls_service.check_expiry(db)  # срок сертификата — в том же цикле
                db.commit()
                out = arc.cycle(db)
                if out is None:
                    fails = 0
                    events_service.resolve(db, "archive_failed")
                    db.commit()
                    return 60
                fails = 0 if out["ok"] else fails + 1
                if fails == 3:
                    events_service.emit(
                        db,
                        "archive",
                        "archive_failed",
                        "Файлы не отправляются во внешний архив 3 раза подряд",
                        level="warning",
                        details={"error": str(out.get("error"))[:300]},
                        recovery_managed=True,
                    )
                elif fails == 0:
                    events_service.resolve(db, "archive_failed")
                db.commit()
                return seconds

        try:
            wait = await asyncio.to_thread(work)
        except Exception:
            log.exception("Ошибка внешнего архива")
            wait = 300
        await asyncio.sleep(wait)


async def _backup_loop(engine: Engine) -> None:
    """Суточная резервная копия (только на главном узле: служба AGI работает там)."""
    from nodus import backup_service as bs

    await asyncio.sleep(120)
    while True:
        wait = 300

        def work() -> int:
            with Session(engine) as db:
                if not bs.due(db):
                    return 300
                try:
                    path = bs.create(db, "auto")
                    log.info("Суточная копия %s, удалено старых: %s", path.name, bs.prune(db))
                    events_service.resolve(db, "backup_failed")
                    db.commit()
                    return 300
                except Exception as e:
                    log.exception("Суточная копия не сделана")
                    db.rollback()
                    events_service.emit(
                        db,
                        "backups",
                        "backup_failed",
                        "Суточная резервная копия не сделана",
                        level="error",
                        details={"error": f"{type(e).__name__}: {e}"[:300]},
                        recovery_managed=True,
                    )
                    db.commit()
                    return 3600  # повторять не чаще раза в час

        try:
            wait = await asyncio.to_thread(work)
        except Exception:
            log.exception("Ошибка цикла копий")
        await asyncio.sleep(wait)


async def _transcribe_loop(engine: Engine) -> None:
    """Каждые 5 с: отметка «жива», перезагрузка модели по запросу, одна запись (ручные всегда)."""
    await asyncio.sleep(45)
    while True:

        def work() -> int:
            with Session(engine) as db:
                try:
                    done = transcribe_service.tick(db)
                    health_service.task_ok(engine, "transcribe")
                    return done
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка расшифровки записей")
                    health_service.task_failed(engine, "transcribe", exc)
                    return 0

        done = await asyncio.to_thread(work)
        await asyncio.sleep(2 if done else 5)


async def _notify_loop(engine: Engine) -> None:
    """Каждые 20 с: разослать новые события по каналам; раз в час убрать старые закрытые."""
    await asyncio.sleep(15)
    last_purge = 0.0
    while True:

        def work(do_purge: bool) -> None:
            with Session(engine) as db:
                try:
                    notify_service.dispatch(db)
                    voicemail_service.send_pending(db)
                    queue_report_service.send_weekly(db)
                    if do_purge:
                        events_service.purge(db)
                        voicemail_service.purge(db)
                        db.commit()
                    health_service.task_ok(engine, "notify")
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка рассылки событий")
                    health_service.task_failed(engine, "notify", exc)

        now = time.monotonic()
        do_purge = now - last_purge > 3600
        if do_purge:
            last_purge = now
        await asyncio.to_thread(work, do_purge)
        await asyncio.sleep(20)


async def _syslog_loop(engine: Engine) -> None:
    """Каждые 10 с: переслать новые записи журнала и события на внешний syslog."""
    await asyncio.sleep(10)
    while True:

        def work() -> None:
            with Session(engine) as db:
                try:
                    syslog_service.forward(db)
                    db.commit()
                    health_service.task_ok(engine, "syslog")
                except Exception as exc:
                    db.rollback()
                    log.warning("Пересылка в syslog: %s", exc)
                    health_service.task_failed(engine, "syslog", exc)

        await asyncio.to_thread(work)
        await asyncio.sleep(10)


async def _webhook_loop(engine: Engine) -> None:
    """Каждые 3 с: отправить накопленные события звонков получателям webhook."""
    await asyncio.sleep(5)
    n = 0
    while True:

        def work(do_purge: bool) -> None:
            with Session(engine) as db:
                try:
                    webhook_service.deliver(db)
                    if do_purge:
                        webhook_service.purge(db)
                    health_service.task_ok(engine, "webhook")
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка отправки webhook")
                    health_service.task_failed(engine, "webhook", exc)

        n += 1
        await asyncio.to_thread(work, n % 1200 == 0)
        await asyncio.sleep(3)


async def _resource_loop(engine: Engine) -> None:
    """Замеры памяти и файлов служб (resources.interval_seconds), события о росте."""
    await asyncio.sleep(30)
    last_purge = 0.0
    while True:

        def work(do_purge: bool) -> int:
            with Session(engine) as db:
                try:
                    wait = int(get_setting(db, "resources.interval_seconds"))
                    if wait <= 0:
                        return 300
                    resource_service.take(db, resource_service.find_pids())
                    resource_service.check(db)
                    if do_purge:
                        resource_service.purge(db)
                    db.commit()
                    health_service.task_ok(engine, "resources")
                    return wait
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка замера ресурсов")
                    health_service.task_failed(engine, "resources", exc)
                    return 300

        now = time.monotonic()
        do_purge = now - last_purge > 3600
        if do_purge:
            last_purge = now
        wait = await asyncio.to_thread(work, do_purge)
        await asyncio.sleep(max(wait, 60))


async def _ldap_loop(engine: Engine) -> None:
    """Раз в 10 минут: обновить справочник из каталога и из 1С, если задан срок sync_hours."""
    await asyncio.sleep(120)
    sources = (("ldap", "каталога", ldap_service.fetch), ("onec", "1С", onec_service.fetch))
    while True:

        def work() -> None:
            for scope, title, fetch in sources:
                with Session(engine) as db:
                    try:
                        if not ldap_service.sync_due(db, scope):
                            continue
                        res: dict[str, Any]
                        try:
                            res = ldap_service.apply(db, fetch(db), None, scope)
                        except ldap_service.LdapError as e:
                            res = {"error": str(e)}
                            events_service.emit(db, scope, f"{scope}_sync_failed",
                                                f"Справочник из {title} не обновлён: {e}",
                                                level="warning", dedupe_key=scope,
                                                recovery_managed=True)  # fmt: skip
                        else:
                            events_service.resolve(db, f"{scope}_sync_failed", scope)
                        row = db.scalar(select(Setting).where(Setting.key == f"{scope}.last_sync"))
                        if row is not None:
                            row.value = {**res, "at": clock.utcnow().isoformat()}
                        db.commit()
                        health_service.task_ok(engine, "ldap")
                    except Exception as exc:
                        db.rollback()
                        log.exception("Ошибка обновления справочника из %s", title)
                        health_service.task_failed(engine, "ldap", exc)

        await asyncio.to_thread(work)
        await asyncio.sleep(600)


async def _quality_loop(engine: Engine) -> None:
    """Раз в 5 минут: события по телефонам и линиям с плохим качеством связи."""
    await asyncio.sleep(90)
    while True:

        def work() -> None:
            with Session(engine) as db:
                try:
                    quality_service.check(db)
                    db.commit()
                    health_service.task_ok(engine, "quality")
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка проверки качества связи")
                    health_service.task_failed(engine, "quality", exc)

        await asyncio.to_thread(work)
        await asyncio.sleep(300)


async def _trunk_loop(engine: Engine) -> None:
    """Автоматическая проверка линий (monitoring.trunk_check_seconds, 0 — выключено)."""
    await asyncio.sleep(45)
    while True:

        def work() -> int:
            with Session(engine) as db:
                seconds = int(get_setting(db, "monitoring.trunk_check_seconds"))
                if seconds <= 0:
                    return 60
                try:
                    for t in db.scalars(
                        select(Trunk).where(Trunk.is_deleted.is_(False), Trunk.enabled.is_(True))
                    ):
                        ok, note = probe(t.host, t.port, t.transport)
                        t.last_check_at, t.last_check_ok = clock.utcnow(), ok
                        t.last_check_note = note[:255]
                        events_service.trunk_event(db, t, ok, note)
                    db.commit()
                    health_service.task_ok(engine, "trunks")
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка проверки линий")
                    health_service.task_failed(engine, "trunks", exc)
                return seconds

        await asyncio.sleep(await asyncio.to_thread(work))


async def _trace_loop(engine: Engine) -> None:
    """Выключает трассировку SIP, когда вышло время."""
    while True:

        def work() -> None:
            with Session(engine) as db:
                try:
                    if maintenance_service.check_expiry(db):
                        write_audit(db, "sip_trace_stopped", object_type="maintenance",
                                    details={"reason": "время вышло"})  # fmt: skip
                    db.commit()
                    health_service.task_ok(engine, "trace")
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка проверки трассировки SIP")
                    health_service.task_failed(engine, "trace", exc)

        await asyncio.to_thread(work)
        await asyncio.sleep(15)


async def _stale_loop(engine: Engine) -> None:
    """Раз в 30 секунд закрывает записи «идёт», у которых в Asterisk уже нет канала."""
    await asyncio.sleep(50)
    while True:
        try:
            channels = await stale_calls.live_channels(conference_service.ami_factory)

            def work(found: list[dict[str, str]] = channels) -> int:
                with Session(engine) as db:
                    n = stale_calls.close_stale(db, found)
                    db.commit()
                    return n

            if await asyncio.to_thread(work):
                log.info("Закрыты зависшие записи журнала звонков")
        except Exception:  # Asterisk может быть недоступен — просто пробуем позже
            log.debug("Проверка зависших звонков пропущена", exc_info=True)
        await asyncio.sleep(30)


async def _disk_loop(engine: Engine) -> None:
    """Контроль места на дисках узла (disk.check_seconds, 0 — выключено) и автоочистка записей."""
    await asyncio.sleep(40)
    while True:

        def work() -> int:
            with Session(engine) as db:
                try:
                    seconds = int(get_setting(db, "disk.check_seconds"))
                    if seconds <= 0:
                        return 60
                    out = disk_service.autoclean(db)
                    if out.get("deleted"):
                        log.info("Автоочистка записей: %s", out)
                    disk_service.check(db)
                    db.commit()
                    health_service.task_ok(engine, "disk")
                    return seconds
                except Exception as exc:
                    db.rollback()
                    log.exception("Ошибка контроля диска")
                    health_service.task_failed(engine, "disk", exc)
                    return 300

        await asyncio.sleep(await asyncio.to_thread(work))


async def _reboot_loop(engine: Engine) -> None:
    """Перезагрузка телефонов по расписанию (раз в минуту проверяем, не пора ли)."""
    from nodus import reboot_service as rs

    await asyncio.sleep(90)
    while True:
        try:
            await asyncio.to_thread(rs.tick, engine)
        except Exception:
            log.exception("Ошибка перезагрузки телефонов по расписанию")
        await asyncio.sleep(60)


async def _conference_loop(engine: Engine) -> None:
    """Запуски конференций выполняются станцией, независимо от открытого браузера."""
    from nodus.conference_planner import tick

    await asyncio.sleep(15)
    while True:
        try:
            await asyncio.to_thread(tick, engine)
        except Exception:
            log.exception("Ошибка расписания конференций")
        await asyncio.sleep(15)


async def serve(port: int | None = None, host: str = "127.0.0.1") -> None:
    engine = make_engine()
    if port is None:
        with Session(engine) as db:
            port = int(get_setting(db, "asterisk.agi_port"))
    server = await asyncio.start_server(make_handler(engine), host, port)
    purge_task = asyncio.create_task(_purge_loop(engine))  # noqa: F841
    paging_task = asyncio.create_task(paging_service.paging_loop(engine))  # noqa: F841
    sync_task = asyncio.create_task(_sync_loop(engine))  # noqa: F841
    backup_task = asyncio.create_task(_backup_loop(engine))  # noqa: F841
    archive_task = asyncio.create_task(_archive_loop(engine))  # noqa: F841
    notify_task = asyncio.create_task(_notify_loop(engine))  # noqa: F841
    trunk_task = asyncio.create_task(_trunk_loop(engine))  # noqa: F841
    hook_task = asyncio.create_task(_webhook_loop(engine))  # noqa: F841
    syslog_task = asyncio.create_task(_syslog_loop(engine))  # noqa: F841
    quality_task = asyncio.create_task(_quality_loop(engine))  # noqa: F841
    ldap_task = asyncio.create_task(_ldap_loop(engine))  # noqa: F841
    res_task = asyncio.create_task(_resource_loop(engine))  # noqa: F841
    text_task = asyncio.create_task(_transcribe_loop(engine))  # noqa: F841
    guard_task = asyncio.create_task(sipguard_service.watch(engine))  # noqa: F841
    disk_task = asyncio.create_task(_disk_loop(engine))  # noqa: F841
    trace_task = asyncio.create_task(_trace_loop(engine))  # noqa: F841
    stale_task = asyncio.create_task(_stale_loop(engine))  # noqa: F841
    reboot_task = asyncio.create_task(_reboot_loop(engine))  # noqa: F841
    conference_task = asyncio.create_task(_conference_loop(engine))  # noqa: F841
    health_task = asyncio.create_task(health_service.watch(engine, "agi"))  # noqa: F841
    log.info("AGI слушает %s:%s", host, port)
    async with server:
        await server.serve_forever()


def run(port: int | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(serve(port))
