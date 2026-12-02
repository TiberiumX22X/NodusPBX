"""Перезагрузка телефонов пачками и по расписанию.

Телефоны получают команду по HTTP; чтобы они не поднимали регистрации и не качали настройку
одновременно, команды уходят пачками: в пачке — несколько аппаратов подряд, между пачками пауза.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from nodus import clock
from nodus import provisioning as pv
from nodus.audit import write_audit
from nodus.models import Cdr, Device, Extension, PhoneModel, Setting
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

log = logging.getLogger(__name__)

WEEKDAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
# станция была выключена в назначенное время: позже двух часов запуск уже не стартует
WINDOW = timedelta(hours=2)
TIME_RE = re.compile(r"([01]\d|2[0-3]):[0-5]\d")

_active = threading.Event()  # идёт отправка в этом процессе: вторую параллельно не запускаем


def is_running() -> bool:
    return _active.is_set()


def begin() -> None:
    """Занять метку до запуска потока, чтобы второй запрос не проскочил в промежутке."""
    _active.set()


Job = tuple[int, str, str, str]  # (id устройства, MAC, адрес, пароль администратора)


def busy_numbers(db: Session) -> set[str]:
    rows = db.execute(
        select(Cdr.caller, Cdr.callee).where(
            Cdr.ended_at.is_(None),
            Cdr.disposition == "in_progress",
            Cdr.started_at > clock.utcnow() - timedelta(hours=6),
        )
    ).all()
    return {x for r in rows for x in r if x}


def collect(
    db: Session, ids: list[int] | None, force: bool
) -> tuple[list[Job], list[dict[str, Any]]]:
    """Кого перезагружать (`ids=None` — все устройства) и кого пропустить с причиной."""
    busy = set() if force else busy_numbers(db)
    models = {m.id: m for m in db.scalars(select(PhoneModel))}
    exts = {e.id: e.number for e in db.scalars(select(Extension))}
    q = select(Device).where(Device.is_deleted.is_(False)).order_by(Device.id)
    if ids is not None:
        q = q.where(Device.id.in_(ids))
    jobs: list[Job] = []
    skipped: list[dict[str, Any]] = []
    for d in db.scalars(q):
        enc = (models[d.model_id].params or {}).get("admin_password_enc")
        reason = None
        if (models[d.model_id].vendor or "").lower() == "fanvil":
            reason = "unsupported_vendor"
        elif not d.last_ip:
            reason = "no_ip"
        elif not enc:
            reason = "no_password"
        elif {exts.get(d.extension_id), exts.get(d.extension2_id)} & busy - {None}:
            reason = "busy"
        if reason:
            skipped.append({"device_id": d.id, "mac": pv.display_mac(d.mac), "reason": reason})
        else:
            jobs.append((d.id, d.mac, d.last_ip, pv.decrypt(enc)))
    return jobs, skipped


def batches(jobs: list[Job], size: int) -> list[list[Job]]:
    size = max(1, size)
    return [jobs[i : i + size] for i in range(0, len(jobs), size)]


def estimate_seconds(count: int, size: int, pause: int) -> int:
    """Сколько примерно займёт отправка: паузы между пачками (сама команда — доли секунды)."""
    return max(0, len(batches([None] * count, size)) - 1) * pause  # type: ignore[list-item]


def run(
    engine: Engine,
    jobs: list[Job],
    size: int,
    pause: float,
    action: str,
    user_id: int | None,
    ip: str | None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Отправить команды пачками и записать итог в журнал. Блокирует поток до конца."""
    groups = batches(jobs, size)
    results: list[dict[str, Any]] = []
    _active.set()
    try:
        for gi, group in enumerate(groups):
            for device_id, mac, addr, password in group:
                ok, err = pv.reboot_device(addr, password)
                results.append({"device_id": device_id, "mac": mac, "ok": ok, "error": err})
            if gi < len(groups) - 1:
                pv.pause(pause)
    finally:
        _active.clear()
    summary = {
        "ok": sum(r["ok"] for r in results),
        "failed": [r for r in results if not r["ok"]],
        **(extra or {}),
    }
    with Session(engine, expire_on_commit=False) as db:
        write_audit(db, action, user_id=user_id, object_type="device", details=summary, ip=ip)
        db.commit()
    return summary


# ---- расписание ----------------------------------------------------------------------------------


def due(db: Session) -> str | None:
    """Дата (по времени станции), за которую пора перезагружать; None — не сейчас."""
    if not get_setting(db, "provisioning.reboot_schedule_enabled"):
        return None
    now = clock.utcnow().astimezone(station_tz(db))
    if WEEKDAYS[now.weekday()] not in get_setting(db, "provisioning.reboot_days"):
        return None
    hhmm = str(get_setting(db, "provisioning.reboot_time"))
    if not TIME_RE.fullmatch(hhmm):
        return None
    target = now.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
    if not target <= now < target + WINDOW:
        return None
    today = now.date().isoformat()
    return None if get_setting(db, "provisioning.reboot_last_run") == today else today


def tick(engine: Engine) -> dict[str, Any] | None:
    """Раз в минуту из фонового цикла: если пора — перезагрузить всех (занятых пропустить)."""
    if is_running():
        return None
    with Session(engine) as db:
        today = due(db)
        if today is None:
            return None
        # сначала отметка «сегодня сделано»: сбой посреди прогона не должен вызвать повтор
        row = db.scalar(select(Setting).where(Setting.key == "provisioning.reboot_last_run"))
        row.value = today
        jobs, skipped = collect(db, None, False)
        size = int(get_setting(db, "provisioning.reboot_batch_size"))
        pause = int(get_setting(db, "provisioning.reboot_pause_seconds"))
        write_audit(
            db, "devices_reboot_scheduled", object_type="device",
            details={"queued": len(jobs), "skipped": skipped}, ip=None,
        )  # fmt: skip
        db.commit()
    if not jobs:
        return {"queued": 0}
    summary = run(engine, jobs, size, pause, "devices_reboot_done", None, None, {"scheduled": True})
    log.info("Перезагрузка по расписанию: %s из %s", summary["ok"], len(jobs))
    return summary
