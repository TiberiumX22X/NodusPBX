"""Постоянное расписание. Запуск отмечается ДО звонков: после сбоя не звоним повторно."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus import clock, sound_pack
from nodus import conference_service as cs
from nodus.audit import write_audit
from nodus.models import (
    Cdr,
    ConferenceLeg,
    ConferenceRoom,
    ConferenceRun,
    ConferenceSchedule,
    ConferenceTemplate,
    Extension,
)


@contextmanager
def room_guard(db: Session, rid: int):  # noqa: ANN201
    """Один набор/завершение на комнату, включая промежуточный commit перед AMI.

    Сессионная блокировка на отдельном соединении переживает commit основного Session.
    После смерти процесса соединение освобождает блокировку автоматически.
    """
    with db.get_bind().connect() as conn:
        args = {"rid": rid}
        if not conn.scalar(text("SELECT pg_try_advisory_lock(207004, :rid)"), args):
            raise cs.ConfError("Комната выполняет другую команду. Повторите через несколько секунд")
        try:
            yield
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(207004, :rid)"), args)


def members(
    db: Session, ids: list[int], muted_ids: list[int] | None = None
) -> list[dict[str, Any]]:
    ids = sorted(set(ids))
    found = list(
        db.scalars(
            select(Extension)
            .where(
                Extension.id.in_(ids), Extension.is_deleted.is_(False), Extension.status == "active"
            )
            .order_by(Extension.number)
        )
    )
    if not ids or len(found) != len(ids):
        raise cs.ConfError(
            "Выберите действующие добавочные: один из участников удалён или выключен", 422
        )
    return [
        {"id": e.id, "number": e.number, "name": e.name, "start_muted": e.id in (muted_ids or [])}
        for e in found
    ]


def new_run(db: Session, room: ConferenceRoom, title: str, source: str) -> ConferenceRun:
    row = ConferenceRun(
        room_id=room.id,
        room_number=room.number,
        room_name=room.name,
        title=title,
        source=source,
        started_at=clock.utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def track_phone(db: Session, cdr: Cdr, room_id: int) -> None:
    room = db.get(ConferenceRoom, room_id)
    if room is None:
        return
    run = new_run(db, room, "Вход с телефона", "phone")
    run.state = "sent"
    db.add(ConferenceLeg(cdr_id=cdr.id, run_id=run.id))


def check_join(db: Session, cdr_id: int) -> dict[str, str]:
    cdr = db.get(Cdr, cdr_id)
    if cdr is None or cdr.reason == "Приглашение отменено оператором":
        return {"NODUS_CONF_ALLOWED": "0"}
    result = {"NODUS_CONF_ALLOWED": "1"}
    leg = db.get(ConferenceLeg, cdr_id)
    result["NODUS_START_MUTED"] = "1" if leg and leg.start_muted else "0"
    result["NODUS_LANG"] = (
        sound_pack.LANG
        if sound_pack.language(db) == sound_pack.LANG and sound_pack.has_files(db)
        else ""
    )
    room = db.scalar(
        select(ConferenceRoom)
        .join(ConferenceRun, ConferenceRun.room_id == ConferenceRoom.id)
        .join(ConferenceLeg, ConferenceLeg.run_id == ConferenceRun.id)
        .where(ConferenceLeg.cdr_id == cdr_id)
    )
    if room is not None:
        # Владельца файла выбираем при фактическом входе, а не при отправке приглашений:
        # первый приглашённый мог не ответить, тогда записывает первый ответивший.
        result["NODUS_REC"] = (
            cdrs.recording_path(db, cdr) if room.record and not cs.is_active(room.number) else ""
        )
    return result


def next_time(at: datetime, recurrence: str, zone: str, now: datetime) -> datetime:
    """Сохраняем местное время при переходах DST, пропуская несуществующее время."""
    if recurrence == "once":
        return at
    local = at.astimezone(ZoneInfo(zone))
    step = timedelta(days=7 if recurrence == "weekly" else 1)
    # Большой простой не должен породить тысячи итераций.
    delta = (now.astimezone(local.tzinfo).date() - local.date()).days
    local += step * max(1, delta // step.days)
    while local.astimezone(UTC) <= now:
        local += step
    # Round-trip нормализует весенний пропуск часа к ближайшему существующему времени.
    return local.astimezone(UTC)


def run_template(
    db: Session, template: ConferenceTemplate, source: str = "template"
) -> dict[str, int]:
    room = db.get(ConferenceRoom, template.room_id) if template.room_id else None
    if room is None:
        raise cs.ConfError("Комната шаблона удалена. Выберите другую комнату", 409)
    return cs.invite_members(
        db, room, members(db, template.member_ids, template.muted_member_ids), template.name, source
    )


def tick(engine: Engine) -> int:
    """Выбирает задания с SKIP LOCKED. Просроченные >5 минут не вызывают телефоны.

    Не повторяем неясный результат AMI: он виден в истории и требует решения оператора.
    PostgreSQL на standby read-only: этот цикл, как и AGI, работает только на primary.
    """
    count = 0
    for _ in range(20):
        with Session(engine, expire_on_commit=False) as db:
            if db.scalar(text("SHOW transaction_read_only")) == "on":
                return count
            now = clock.utcnow()
            job = db.scalar(
                select(ConferenceSchedule)
                .where(ConferenceSchedule.enabled.is_(True), ConferenceSchedule.next_run_at <= now)
                .order_by(ConferenceSchedule.next_run_at)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if job is None:
                break
            template = db.get(ConferenceTemplate, job.template_id)
            room = (
                db.get(ConferenceRoom, template.room_id) if template and template.room_id else None
            )
            late = now - job.next_run_at > timedelta(minutes=5)
            if job.recurrence == "once":
                job.enabled = False
            else:
                job.next_run_at = next_time(job.next_run_at, job.recurrence, job.timezone, now)
            # Не допускаем повторов даже при остановке процесса после commit/до AMI.
            job.last_note = "Запуск начат; при обрыве результат проверьте в истории"
            run = new_run(db, room, template.name, "schedule") if room and template else None
            if run and late:
                run.state, run.note = "missed", "Пропущено: станция опоздала более чем на 5 минут"
            if late or room is None:
                job.last_note = run.note if run else "Комната удалена; запуск пропущен"
            db.commit()
            count += 1
            if late or room is None or template is None or run is None:
                continue
            job_id = job.id
            try:
                result = cs.invite_members(
                    db,
                    room,
                    members(db, template.member_ids, template.muted_member_ids),
                    template.name,
                    "schedule",
                    run.id,
                )
                note = f"Приглашений: {result['called']}; не отправлено: {result['failed']}"
            except Exception as exc:  # результат неопределён — автоматически не повторяем
                db.rollback()
                run = db.get(ConferenceRun, run.id)
                if run is not None:
                    run.state, run.note = "failed", str(exc)[:1000]
                note = str(exc)[:1000]
            job = db.scalar(
                select(ConferenceSchedule)
                .where(ConferenceSchedule.id == job_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if job is not None:
                job.last_note = note
            write_audit(
                db,
                "conference_scheduled",
                object_type="conference_room",
                object_id=room.id,
                details={"run_id": run.id if run else None},
            )
            db.commit()
    return count
