"""Аварийное оповещение: сценарии, запуск одной кнопкой, отбой.

Запуск создаёт обычное задание оповещения (paging_service) с высоким приоритетом: оно идёт
вне очереди, а ранее запущенные обычные оповещения останавливаются. Недозвонившимся сообщение
повторяют заданное число раз. Отбой гасит активные запуски сценария и, если задано,
проигрывает сообщение отбоя тем же адресатам.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import events_service
from nodus import paging_service as ps
from nodus.models import AlertScenario, Group, PageJob, SoundFile

KINDS = {"fire": "Пожар", "emergency": "ЧС", "drill": "Учебная тревога", "info": "Информирование"}
PRIORITY = {"fire": 100, "emergency": 100, "drill": 50, "info": 10, "clear": 100}
EVENT_LEVEL = {"fire": "error", "emergency": "error", "drill": "info", "info": "info"}
ACTIVE = ("queued", "running")


class AlertError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def audience_of(db: Session, group_ids: list[int]) -> dict[str, Any]:
    if not group_ids:
        return {"kind": "all"}
    found = set(
        db.scalars(select(Group.id).where(Group.id.in_(group_ids), Group.kind == "division"))
    )
    if found != set(group_ids):
        raise AlertError("Выберите существующие группы", 422)
    return {"kind": "groups", "group_ids": sorted(found)}


def active_jobs(db: Session, scenario_id: int | None = None) -> list[PageJob]:
    q = select(PageJob).where(PageJob.status.in_(ACTIVE), PageJob.kind.is_not(None))
    if scenario_id is not None:
        q = q.where(PageJob.scenario_id == scenario_id)
    return list(db.scalars(q.order_by(PageJob.id)))


def _job(db: Session, user_id: int, sc: AlertScenario, kind: str, sound_id: int | None) -> PageJob:
    sound = db.get(SoundFile, sound_id) if sound_id else None
    if sound is None:
        raise AlertError("У сценария не выбрано голосовое сообщение", 422)
    try:
        job = ps.create_job(db, user_id, sound, sc.mode, audience_of(db, list(sc.group_ids)))
    except ValueError as e:
        raise AlertError(str(e)) from e
    job.scenario_id, job.scenario_name, job.kind = sc.id, sc.name, kind
    job.priority = PRIORITY[kind]
    job.repeat_count = sc.repeat_count if kind != "clear" else 1
    job.repeat_pause = sc.repeat_pause
    return job


def launch(db: Session, user_id: int, sc: AlertScenario) -> PageJob:
    """Запустить тревогу. Обычные оповещения с меньшим приоритетом останавливаются."""
    if not sc.enabled:
        raise AlertError("Сценарий выключен")
    if active_jobs(db, sc.id):
        raise AlertError("Эта тревога уже идёт: сначала дайте отбой")
    job = _job(db, user_id, sc, sc.kind, sc.sound_id)
    for other in db.scalars(select(PageJob).where(PageJob.status.in_(ACTIVE),
                                                  PageJob.priority < job.priority,
                                                  PageJob.id != job.id)):  # fmt: skip
        other.cancel_requested = True
        if other.status == "queued":
            other.status = "cancelled"
    events_service.emit(
        db, "alert", f"alert_{sc.kind}", f"Запущена тревога: {sc.name}",
        level=EVENT_LEVEL[sc.kind], dedupe_key=str(sc.id),
        details={"scenario": sc.name, "job": job.id, "total": job.total},
    )  # fmt: skip
    return job


def clear(db: Session, user_id: int, sc: AlertScenario) -> tuple[int, PageJob | None]:
    """Отбой: остановить активные запуски; вернуть (сколько остановлено, запуск сообщения отбоя)."""
    stopped = 0
    for j in active_jobs(db, sc.id):
        j.cancel_requested = True
        if j.status == "queued":
            j.status = "cancelled"
        stopped += 1
    events_service.resolve(db, f"alert_{sc.kind}", str(sc.id))
    job = None
    if sc.clear_sound_id:
        try:
            job = _job(db, user_id, sc, "clear", sc.clear_sound_id)
        except AlertError:
            job = None  # отбой без сообщения: адресатов на связи нет
    return stopped, job
