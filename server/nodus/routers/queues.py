"""Очереди обслуживания, голосовые меню (IVR) и голосовые файлы."""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import wave
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from nodus import callflow_service as cf
from nodus import media_service as ms
from nodus.deps import Ctx
from nodus.models import (
    CallQueue,
    CallQueueMember,
    Extension,
    IvrMenu,
    IvrOption,
    SoundFile,
)
from nodus.models.queues import IVR_DESTS, QUEUE_FALLBACKS, QUEUE_STRATEGIES
from nodus.routers.callflow import _audit, _guard_delete, _name, _number, edit
from nodus.settings_store import get_setting
from nodus.upload import read_limited

router = APIRouter(prefix="/api", tags=["queues"])
MAX_SOUND_BYTES = 10 * 1024 * 1024
MAX_SOUND_SECONDS = 300
NAME_RE = re.compile(r"^.{1,128}$")


def _ranged(low: int, high: int, what: str):
    def check(v: int) -> int:
        if not low <= v <= high:
            raise ValueError(f"{what}: от {low} до {high}")
        return v

    return check


# ---- очереди -------------------------------------------------------------------------------


class QueueMemberIn(BaseModel):
    extension_id: int
    penalty: int = 0

    _p = field_validator("penalty")(lambda cls, v: _ranged(0, 20, "Приоритет")(v))


class QueueIn(BaseModel):
    number: str
    name: str
    strategy: str = "ringall"
    agent_timeout: int = 20
    wrapup_seconds: int = 5
    max_wait: int = 300
    max_length: int = 0
    announce_position: bool = True
    announce_seconds: int = 60
    join_empty: bool = False
    fallback_type: str = "none"
    fallback_id: int | None = None
    members: list[QueueMemberIn] = []

    _n = field_validator("number")(lambda cls, v: _number(v))
    _nm = field_validator("name")(lambda cls, v: _name(v))
    _at = field_validator("agent_timeout")(lambda cls, v: _ranged(5, 120, "Звонок оператору, с")(v))
    _wu = field_validator("wrapup_seconds")(lambda cls, v: _ranged(0, 600, "Пауза после звонка")(v))
    _mw = field_validator("max_wait")(lambda cls, v: _ranged(10, 7200, "Ожидание, с")(v))
    _ml = field_validator("max_length")(lambda cls, v: _ranged(0, 500, "Длина очереди")(v))
    _as = field_validator("announce_seconds")(lambda cls, v: _ranged(15, 600, "Период, с")(v))

    @field_validator("strategy")
    @classmethod
    def _s(cls, v: str) -> str:
        if v not in QUEUE_STRATEGIES:
            raise ValueError("Порядок вызова операторов: " + ", ".join(QUEUE_STRATEGIES))
        return v


def _queue_view(ctx: Ctx, q: CallQueue) -> dict[str, Any]:
    rows = ctx.db.execute(
        select(Extension.id, Extension.number, Extension.name, CallQueueMember.penalty)
        .join(CallQueueMember, CallQueueMember.extension_id == Extension.id)
        .where(CallQueueMember.queue_id == q.id, Extension.is_deleted.is_(False))
        .order_by(CallQueueMember.id)
    ).all()
    return {
        "id": q.id, "number": q.number, "name": q.name, "strategy": q.strategy,
        "agent_timeout": q.agent_timeout, "wrapup_seconds": q.wrapup_seconds,
        "max_wait": q.max_wait, "max_length": q.max_length,
        "announce_position": q.announce_position, "announce_seconds": q.announce_seconds,
        "join_empty": q.join_empty, "fallback_type": q.fallback_type,
        "fallback_id": q.fallback_id,
        "fallback": cf.dest_label(ctx.db, q.fallback_type, q.fallback_id),
        "members": [{"id": r[0], "number": r[1], "name": r[2], "penalty": r[3]} for r in rows],
    }  # fmt: skip


def _queue_apply(ctx: Ctx, q: CallQueue, body: QueueIn) -> None:
    db = ctx.db
    if body.fallback_type not in QUEUE_FALLBACKS:
        raise HTTPException(422, "Если никто не ответил: добавочный, группа или отбой")
    cf.validate_dest(db, body.fallback_type, body.fallback_id)
    ids = [m.extension_id for m in body.members]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Оператор указан дважды")
    found = {
        e.id
        for e in db.scalars(
            select(Extension).where(Extension.id.in_(ids), Extension.is_deleted.is_(False))
        )
    }
    if found != set(ids):
        raise HTTPException(422, "Среди операторов есть несуществующий добавочный")
    for f in ("number", "name", "strategy", "agent_timeout", "wrapup_seconds", "max_wait",
              "max_length", "announce_position", "announce_seconds", "join_empty",
              "fallback_type"):  # fmt: skip
        setattr(q, f, getattr(body, f))
    q.fallback_id = body.fallback_id if body.fallback_type != "none" else None
    q.updated_by = ctx.user.id
    db.flush()
    db.query(CallQueueMember).filter(CallQueueMember.queue_id == q.id).delete()
    for m in body.members:
        db.add(CallQueueMember(queue_id=q.id, extension_id=m.extension_id, penalty=m.penalty))
    db.flush()


@router.get("/queues")
def list_queues(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [
        _queue_view(ctx, q) for q in ctx.db.scalars(select(CallQueue).order_by(CallQueue.number))
    ]


@router.post("/queues", status_code=201)
def create_queue(body: QueueIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    cf.check_new_number(ctx.db, body.number)
    q = CallQueue(number=body.number, name=body.name)
    ctx.db.add(q)
    try:
        _queue_apply(ctx, q, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Очередь с таким названием или номером уже есть") from e
    _audit(ctx, "queue_created", "queue", q.id, {"number": q.number, "name": q.name})
    ctx.db.commit()
    return _queue_view(ctx, q)


def _queue_or_404(ctx: Ctx, qid: int) -> CallQueue:
    q = ctx.db.get(CallQueue, qid)
    if q is None:
        raise HTTPException(404, "Очередь не найдена")
    return q


@router.put("/queues/{qid}")
def update_queue(qid: int, body: QueueIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    q = _queue_or_404(ctx, qid)
    cf.check_new_number(ctx.db, body.number, ("queue", q.id))
    try:
        _queue_apply(ctx, q, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Очередь с таким названием или номером уже есть") from e
    _audit(ctx, "queue_changed", "queue", q.id, {"number": q.number, "name": q.name})
    ctx.db.commit()
    return _queue_view(ctx, q)


@router.delete("/queues/{qid}")
def delete_queue(qid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    q = _queue_or_404(ctx, qid)
    _guard_delete(ctx, "queue", q.id)
    _audit(ctx, "queue_deleted", "queue", q.id, {"number": q.number, "name": q.name})
    ctx.db.delete(q)
    ctx.db.commit()
    return {"status": "deleted"}


# ---- голосовые файлы -----------------------------------------------------------------------


def _sounds_dir(ctx: Ctx) -> str:
    return str(get_setting(ctx.db, "ivr.sounds_dir"))


def sound_file_path(base_dir: str, sound_id: int) -> str:
    return os.path.join(base_dir, f"{sound_id}.wav")


def _sound_view(s: SoundFile, used: int = 0) -> dict[str, Any]:
    return {"id": s.id, "name": s.name, "size_bytes": s.size_bytes,
            "duration_ms": s.duration_ms, "used_by": used}  # fmt: skip


def check_wav(data: bytes) -> int:
    """Проверяет формат (wav, PCM, 8 кГц, 16 бит, моно). Возвращает длительность, мс."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            ok = (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (8000, 2, 1)
            frames = w.getnframes()
    except (wave.Error, EOFError) as e:
        raise HTTPException(422, "Файл не похож на wav (PCM)") from e
    if not ok:
        raise HTTPException(
            422,
            "Нужен wav: 8000 Гц, 16 бит, моно (например: ffmpeg -i in.mp3 -ar 8000 -ac 1 out.wav)",
        )
    ms = frames * 1000 // 8000
    if not 0 < ms <= MAX_SOUND_SECONDS * 1000:
        raise HTTPException(422, f"Длительность: до {MAX_SOUND_SECONDS} с")
    return ms


def convert_to_wav(data: bytes) -> bytes:
    """Если файл не в нужном формате wav, приводит его к 8000 Гц, 16 бит, моно через ffmpeg."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            if (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (8000, 2, 1):
                return data
    except (wave.Error, EOFError):
        pass
    exe = shutil.which("ffmpeg")
    if exe is None:
        return data  # дальше check_wav объяснит, какой формат нужен
    # выход пишем в файл, а не в канал: у wav в канале длина данных не заполняется
    with tempfile.TemporaryDirectory(prefix="snd-") as tmp:
        out = os.path.join(tmp, "out.wav")
        try:
            r = subprocess.run(  # noqa: S603
                [
                    exe,
                    "-v",
                    "error",
                    "-i",
                    "pipe:0",
                    "-ar",
                    "8000",
                    "-ac",
                    "1",
                    "-c:a",
                    "pcm_s16le",
                    "-f",
                    "wav",
                    out,
                ],
                input=data,
                capture_output=True,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as e:
            raise HTTPException(422, "Не удалось преобразовать файл") from e
        if r.returncode != 0 or not os.path.exists(out):
            raise HTTPException(422, "Файл не похож на звук (wav, mp3, ogg, m4a)")
        with open(out, "rb") as f:
            return f.read()


@router.get("/sounds")
def list_sounds(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    out = []
    for s in ctx.db.scalars(select(SoundFile).order_by(SoundFile.name)):
        n = len(ctx.db.scalars(select(IvrMenu.id).where(IvrMenu.sound_id == s.id)).all())
        n += len(ms.usages(ctx.db, s.id))
        out.append(_sound_view(s, n))
    return out


@router.post("/sounds", status_code=201)
async def upload_sound(name: str, request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    name = _name_or_422(name)
    data = await read_limited(request, MAX_SOUND_BYTES, "10 МБ")
    data = convert_to_wav(data)
    ms = check_wav(data)
    s = SoundFile(name=name, size_bytes=len(data), duration_ms=ms,
                  sha256=hashlib.sha256(data).hexdigest(), updated_by=ctx.user.id)  # fmt: skip
    ctx.db.add(s)
    try:
        ctx.db.flush()
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Файл с таким названием уже есть") from e
    base = _sounds_dir(ctx)
    try:
        os.makedirs(base, mode=0o2775, exist_ok=True)
        with open(sound_file_path(base, s.id), "wb") as f:
            f.write(data)
        os.chmod(sound_file_path(base, s.id), 0o664)
    except OSError as e:
        ctx.db.rollback()
        raise HTTPException(500, f"Не удалось сохранить файл в {base}") from e
    _audit(ctx, "sound_uploaded", "sound", s.id, {"name": s.name, "size": s.size_bytes})
    ctx.db.commit()
    return _sound_view(s)


def _name_or_422(v: str) -> str:
    try:
        return _name(v)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def _sound_or_404(ctx: Ctx, sid: int) -> SoundFile:
    s = ctx.db.get(SoundFile, sid)
    if s is None:
        raise HTTPException(404, "Файл не найден")
    return s


@router.get("/sounds/{sid}/audio")
def sound_audio(sid: int, ctx: Ctx = Depends(edit)) -> FileResponse:
    s = _sound_or_404(ctx, sid)
    path = sound_file_path(_sounds_dir(ctx), s.id)
    if not os.path.exists(path):
        raise HTTPException(410, "Файл удалён с диска")
    return FileResponse(path, media_type="audio/wav")


@router.delete("/sounds/{sid}")
def delete_sound(sid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    s = _sound_or_404(ctx, sid)
    names = [m.name for m in ctx.db.scalars(select(IvrMenu).where(IvrMenu.sound_id == s.id))]
    if names:
        raise HTTPException(409, "Используется: меню IVR " + ", ".join(f"«{n}»" for n in names))
    other = ms.usages(ctx.db, s.id)
    if other:
        raise HTTPException(409, "Используется: " + ", ".join(other))
    _audit(ctx, "sound_deleted", "sound", s.id, {"name": s.name})
    path = sound_file_path(_sounds_dir(ctx), s.id)
    ctx.db.delete(s)
    ctx.db.commit()
    try:
        os.remove(path)
    except OSError:
        pass
    return {"status": "deleted"}


# ---- голосовые меню ------------------------------------------------------------------------


class IvrOptionIn(BaseModel):
    digit: str
    dest_type: str
    dest_id: int | None = None

    @field_validator("digit")
    @classmethod
    def _d(cls, v: str) -> str:
        if not re.fullmatch(r"[0-9*#]", v):
            raise ValueError("Клавиша: одна цифра, * или #")
        return v

    @field_validator("dest_type")
    @classmethod
    def _t(cls, v: str) -> str:
        if v not in IVR_DESTS:
            raise ValueError("Назначение: " + ", ".join(IVR_DESTS))
        return v


class IvrIn(BaseModel):
    number: str
    name: str
    sound_id: int | None = None
    wait_seconds: int = 5
    retries: int = 2
    allow_extension_dial: bool = False
    fail_type: str = "none"
    fail_id: int | None = None
    options: list[IvrOptionIn] = []

    _n = field_validator("number")(lambda cls, v: _number(v))
    _nm = field_validator("name")(lambda cls, v: _name(v))
    _w = field_validator("wait_seconds")(lambda cls, v: _ranged(2, 60, "Ожидание нажатия, с")(v))
    _r = field_validator("retries")(lambda cls, v: _ranged(0, 10, "Повторов")(v))


def _ivr_view(ctx: Ctx, m: IvrMenu) -> dict[str, Any]:
    opts = ctx.db.scalars(
        select(IvrOption).where(IvrOption.ivr_id == m.id).order_by(IvrOption.digit)
    ).all()
    sound = ctx.db.get(SoundFile, m.sound_id) if m.sound_id else None
    return {
        "id": m.id, "number": m.number, "name": m.name, "sound_id": m.sound_id,
        "sound": sound.name if sound else None, "wait_seconds": m.wait_seconds,
        "retries": m.retries, "allow_extension_dial": m.allow_extension_dial,
        "fail_type": m.fail_type, "fail_id": m.fail_id,
        "fail": cf.dest_label(ctx.db, m.fail_type, m.fail_id),
        "options": [
            {"digit": o.digit, "dest_type": o.dest_type, "dest_id": o.dest_id,
             "destination": cf.dest_label(ctx.db, o.dest_type, o.dest_id)}
            for o in opts
        ],
    }  # fmt: skip


def _ivr_apply(ctx: Ctx, m: IvrMenu, body: IvrIn) -> None:
    db = ctx.db
    if body.sound_id is not None and db.get(SoundFile, body.sound_id) is None:
        raise HTTPException(422, "Голосовой файл не найден")
    if body.fail_type not in ("none", "extension", "ring_group", "queue"):
        raise HTTPException(422, "Если нет выбора: добавочный, группа, очередь или отбой")
    cf.validate_dest(db, body.fail_type, body.fail_id)
    digits = [o.digit for o in body.options]
    if len(set(digits)) != len(digits):
        raise HTTPException(422, "Клавиша указана дважды")
    for o in body.options:
        cf.validate_dest(db, o.dest_type, o.dest_id)
        if o.dest_type == "ivr" and o.dest_id == m.id:
            raise HTTPException(422, "Пункт меню не может вести на это же меню")
    for f in ("number", "name", "sound_id", "wait_seconds", "retries", "allow_extension_dial",
              "fail_type"):  # fmt: skip
        setattr(m, f, getattr(body, f))
    m.fail_id = body.fail_id if body.fail_type != "none" else None
    m.updated_by = ctx.user.id
    db.flush()
    db.query(IvrOption).filter(IvrOption.ivr_id == m.id).delete()
    for o in body.options:
        db.add(IvrOption(ivr_id=m.id, digit=o.digit, dest_type=o.dest_type,
                         dest_id=o.dest_id if o.dest_type != "none" else None))  # fmt: skip
    db.flush()


@router.get("/ivr")
def list_ivr(ctx: Ctx = Depends(edit)) -> list[dict[str, Any]]:
    return [_ivr_view(ctx, m) for m in ctx.db.scalars(select(IvrMenu).order_by(IvrMenu.number))]


@router.post("/ivr", status_code=201)
def create_ivr(body: IvrIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    cf.check_new_number(ctx.db, body.number)
    m = IvrMenu(number=body.number, name=body.name)
    ctx.db.add(m)
    try:
        _ivr_apply(ctx, m, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Меню с таким названием или номером уже есть") from e
    _audit(ctx, "ivr_created", "ivr", m.id, {"number": m.number, "name": m.name})
    ctx.db.commit()
    return _ivr_view(ctx, m)


def _ivr_or_404(ctx: Ctx, mid: int) -> IvrMenu:
    m = ctx.db.get(IvrMenu, mid)
    if m is None:
        raise HTTPException(404, "Меню не найдено")
    return m


@router.put("/ivr/{mid}")
def update_ivr(mid: int, body: IvrIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    m = _ivr_or_404(ctx, mid)
    cf.check_new_number(ctx.db, body.number, ("ivr", m.id))
    try:
        _ivr_apply(ctx, m, body)
    except IntegrityError as e:
        ctx.db.rollback()
        raise HTTPException(409, "Меню с таким названием или номером уже есть") from e
    _audit(ctx, "ivr_changed", "ivr", m.id, {"number": m.number, "name": m.name})
    ctx.db.commit()
    return _ivr_view(ctx, m)


@router.delete("/ivr/{mid}")
def delete_ivr(mid: int, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    m = _ivr_or_404(ctx, mid)
    _guard_delete(ctx, "ivr", m.id)
    _audit(ctx, "ivr_deleted", "ivr", m.id, {"number": m.number, "name": m.name})
    ctx.db.delete(m)
    ctx.db.commit()
    return {"status": "deleted"}
