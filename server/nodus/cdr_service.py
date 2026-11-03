"""Журнал звонков и записи: начало и конец звонка, путь записи, чистка по срокам хранения."""

from __future__ import annotations

import hashlib
import os
import re
import socket
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import Cdr, Recording
from nodus.settings_store import get_setting

DIAL_TO_DISPOSITION = {
    "ANSWER": "answered",
    "BUSY": "busy",
    "NOANSWER": "no_answer",
    "CANCEL": "no_answer",
}


def peer_name(raw: str) -> str:
    """«PJSIP/1002-0000001a» → «1002»; «PJSIP/trunk-1-0000001b» → «trunk-1»."""
    name = raw.split("/", 1)[-1]
    return re.sub(r"-[0-9a-fA-F]{8}$", "", name)


def node_name() -> str:
    return socket.gethostname()


def start_call(
    db: Session,
    *,
    uniqueid: str | None,
    direction: str,
    caller: str,
    callee: str,
    trunk_id: int | None = None,
    suspicious: bool = False,
    rejected_reason: str | None = None,
    forwarded: tuple[str, str, bool] | None = None,
) -> Cdr:
    row = Cdr(
        uniqueid=uniqueid or None,
        direction=direction,
        caller=caller[:64],
        callee=callee[:64],
        trunk_id=trunk_id,
        started_at=clock.utcnow(),
        suspicious=suspicious,
    )
    if forwarded:
        row.forwarded_to, row.forwarded_by, row.forwarded_sure = forwarded
    if rejected_reason:
        row.disposition = "rejected"
        row.reason = rejected_reason
        row.ended_at = row.started_at
    db.add(row)
    db.flush()
    return row


_TRUNK_TARGET = re.compile(r"^PJSIP/(.+)@trunk-\d+$")


def forward_info(plan: dict[str, Any], dialled: str) -> tuple[str, str, bool] | None:
    """Если звонок не исходящий, а в плане есть набор внешнего номера — это переадресация.

    Возвращает (куда, чей номер, точно ли): «точно», когда в плане нет ни одного
    внутреннего адресата, то есть звонок целиком ушёл наружу («всегда»)."""
    if plan.get("direction", "internal") == "outbound" or plan.get("action") != "dial":
        return None
    external, internal = "", False
    for step in plan.get("steps", []):
        for t in step.get("targets", []):
            m = _TRUNK_TARGET.match(t)
            if m:
                external = external or m.group(1)
            else:
                internal = True
    if not external:
        return None
    by = dialled if plan.get("direction", "internal") == "internal" else ""
    return external[:64], by[:64], not internal


def recording_path(db: Session, cdr: Cdr) -> str:
    """Куда Asterisk пишет разговор; пусто, если запись выключена."""
    if not get_setting(db, "recordings.enabled"):
        return ""
    fmt = re.sub(r"[^a-z0-9]", "", str(get_setting(db, "recordings.format")).lower()) or "wav"
    base = str(get_setting(db, "recordings.dir")).rstrip("/")
    return f"{base}/{cdr.started_at:%Y/%m/%d}/{cdr.id}.{fmt}"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def finish_call(
    db: Session,
    cdr_id: int,
    *,
    duration: int,
    billsec: int,
    dialstatus: str,
    answered_by: str,
    joined: bool = False,
) -> Cdr | None:
    """joined: абонент вошёл в конференцию; Asterisk не считает такой разговор (billsec = 0)."""
    cdr = db.get(Cdr, cdr_id)
    if cdr is None:
        return None
    now = clock.utcnow()
    if joined and billsec <= 0:
        billsec = max(1, int((now - cdr.started_at).total_seconds()))
        duration = max(duration, billsec)
    cdr.ended_at = now
    cdr.duration_seconds = max(duration, 0)
    cdr.billsec = max(billsec, 0)
    if cdr.disposition != "rejected":
        if billsec > 0:
            cdr.disposition = "answered"
            cdr.answered_at = now - timedelta(seconds=billsec)
        else:  # нет разговора: итог по статусу набора
            cdr.disposition = DIAL_TO_DISPOSITION.get(dialstatus.upper(), "failed")
            if cdr.disposition == "answered":  # ответили, но короче секунды
                cdr.answered_at = now
    if answered_by and cdr.disposition == "answered":
        cdr.answered_by = peer_name(answered_by)[:64]
    return cdr


def register_recording(db: Session, cdr_id: int, rec_path: str) -> Recording | None:
    """Запись готова (Asterisk закончил писать файл): строка в recordings с хэшем и сроком."""
    cdr = db.get(Cdr, cdr_id)
    path = Path(rec_path) if rec_path else None
    if cdr is None or cdr.disposition != "answered" or path is None:
        return None
    if not path.is_file() or path.stat().st_size == 0:
        return None
    exists = db.scalar(select(Recording.id).where(Recording.cdr_id == cdr_id))
    if exists:
        return None
    days = int(get_setting(db, "recordings.retention_days"))
    rec = Recording(
        cdr_id=cdr.id,
        node=node_name(),
        path=str(path),
        format=path.suffix.lstrip(".")[:8] or "wav",
        size_bytes=path.stat().st_size,
        sha256=_sha256(path),
        expires_at=clock.utcnow() + timedelta(days=days),
    )
    db.add(rec)
    db.commit()
    return rec


def purge(db: Session) -> dict[str, int]:
    """Удаляет файлы записей и строки журнала, у которых вышел срок хранения."""
    now = clock.utcnow()
    files = 0
    for rec in db.scalars(
        select(Recording).where(Recording.deleted_at.is_(None), Recording.expires_at <= now)
    ):
        try:
            os.remove(rec.path)
        except FileNotFoundError:
            pass
        except OSError:
            continue  # файл не удалился: повторим при следующей чистке
        rec.deleted_at = now
        files += 1
    cutoff = now - timedelta(days=int(get_setting(db, "cdr.retention_days")))
    removed = db.execute(delete(Cdr).where(Cdr.started_at < cutoff)).rowcount
    db.commit()
    return {"files": files, "calls": removed or 0}


def summary(db: Session, since) -> dict[str, Any]:  # noqa: ANN001
    rows = db.execute(select(Cdr.disposition).where(Cdr.started_at >= since)).scalars().all()
    out = {"total": len(rows)}
    for d in ("answered", "no_answer", "busy", "failed", "rejected"):
        out[d] = rows.count(d)
    return out
