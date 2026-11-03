"""Оповещение: кого оповещать, запуск пачками по пулу каналов и групповая рассылка (multicast).

Режим SIP: на каждый телефон идёт вызов через AMI (не больше paging.sip_pool одновременно),
в вызове проигрывается голосовой файл. Режим multicast: файл один раз отправляется потоком RTP
(PCMU) на групповой адрес, телефоны, настроенные на него, воспроизводят сообщение сами.
Обычные звонки не затрагиваются: у оповещения отдельный пул каналов.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import socket
import struct
import time
import wave
from collections.abc import Callable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from nodus import clock
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.models import (
    Extension,
    ExtensionGroup,
    Group,
    PageItem,
    PageJob,
    PsContact,
    SoundFile,
)
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.paging")
MODES = ("sip", "multicast")
COUNTERS = {"answered", "busy", "no_answer", "failed"}
# телефон сам снимает трубку и включает громкую связь (заголовки автоответа Grandstream/Yealink)
AUTO_ANSWER = [
    "PJSIP_HEADER(add,Call-Info)=<sip:nodus>;answer-after=0",
    "PJSIP_HEADER(add,Alert-Info)=info=alert-autoanswer",
]


def sound_base(db: Session, sound_id: int) -> str:
    return os.path.join(str(get_setting(db, "ivr.sounds_dir")), str(sound_id))


def _online_numbers(db: Session) -> set[str]:
    now = int(clock.utcnow().timestamp())
    return {
        c.endpoint
        for c in db.scalars(select(PsContact).where(PsContact.expiration_time > now))
        if c.endpoint
    }


def audience_info(db: Session) -> dict[str, Any]:
    """Сколько адресатов в целом и сколько из них на связи (для экрана)."""
    online = _online_numbers(db)
    exts = {
        e.id: e.number
        for e in db.scalars(
            select(Extension).where(Extension.is_deleted.is_(False), Extension.status == "active")
        )
    }
    members: dict[int, set[int]] = {}
    for gid, eid in db.execute(select(ExtensionGroup.group_id, ExtensionGroup.extension_id)):
        if eid in exts:
            members.setdefault(gid, set()).add(eid)
    groups = []
    for g in db.scalars(select(Group).where(Group.kind == "division").order_by(Group.name)):
        ids = members.get(g.id, set())
        groups.append({
            "id": g.id, "name": g.name, "total": len(ids),
            "online": sum(1 for i in ids if exts[i] in online),
        })  # fmt: skip
    return {
        "all": {"total": len(exts), "online": sum(1 for n in exts.values() if n in online)},
        "groups": groups,
        "multicast": str(get_setting(db, "paging.multicast_address")),
    }


def targets(db: Session, audience: dict[str, Any]) -> tuple[list[tuple[int, str]], int]:
    """Кого вызывать (на связи, по убыванию приоритета групп) и сколько не в сети."""
    online = _online_numbers(db)
    prio: dict[int, int] = {}
    for g, eid in db.execute(
        select(Group.paging_priority, ExtensionGroup.extension_id).join(
            ExtensionGroup, ExtensionGroup.group_id == Group.id
        )
    ):
        prio[eid] = max(prio.get(eid, 0), g)
    q = select(Extension).where(Extension.is_deleted.is_(False), Extension.status == "active")
    if audience.get("kind") == "groups":
        q = q.join(ExtensionGroup, ExtensionGroup.extension_id == Extension.id).where(
            ExtensionGroup.group_id.in_(audience["group_ids"])
        )
    exts = {e.id: e for e in db.scalars(q)}
    live = [e for e in exts.values() if e.number in online]
    live.sort(key=lambda e: (-prio.get(e.id, 0), e.number))
    return [(e.id, e.number) for e in live], len(exts) - len(live)


def create_job(
    db: Session, user_id: int, sound: SoundFile, mode: str, audience: dict[str, Any]
) -> PageJob:
    if mode == "multicast":
        if not str(get_setting(db, "paging.multicast_address")):
            raise ValueError("Адрес multicast не задан: Настройки → Оповещение")
        audience = {"kind": "all"}
    if mode == "sip" and int(get_setting(db, "paging.sip_pool")) < 1:
        raise ValueError("Пул оповещения равен 0: увеличьте его в настройках")
    found, offline = targets(db, audience)
    if not found:
        raise ValueError("Нет ни одного адресата на связи")
    job = PageJob(started_by=user_id, sound_id=sound.id, sound_name=sound.name, mode=mode,
                  audience={**audience, "offline": offline, "duration_ms": sound.duration_ms},
                  total=len(found))  # fmt: skip
    db.add(job)
    db.flush()
    if mode == "sip":
        db.add_all(PageItem(job_id=job.id, extension_id=i, number=n) for i, n in found)
    db.flush()
    return job


# ---- multicast ------------------------------------------------------------------------------


def _ulaw(sample: int) -> int:
    bias, clip = 0x84, 32635
    sign = 0x80 if sample < 0 else 0
    s = min(abs(sample), clip) + bias
    exp = 7
    mask = 0x4000
    while exp > 0 and not s & mask:
        exp -= 1
        mask >>= 1
    mant = (s >> (exp + 3)) & 0x0F
    return ~(sign | (exp << 4) | mant) & 0xFF


_ULAW_TABLE = [_ulaw(i - 32768) for i in range(65536)]


def pcmu_frames(path: str) -> list[bytes]:
    """wav 8 кГц 16 бит моно → кадры PCMU по 20 мс (160 байт)."""
    with wave.open(path) as w:
        raw = w.readframes(w.getnframes())
    n = len(raw) // 2
    samples = struct.unpack(f"<{n}h", raw[: n * 2])
    data = bytes(_ULAW_TABLE[s + 32768] for s in samples)
    frames = [data[i : i + 160] for i in range(0, len(data), 160)]
    if frames and len(frames[-1]) < 160:
        frames[-1] = frames[-1].ljust(160, b"\xff")
    return frames


async def send_multicast(
    path: str, address: str, port: int, ttl: int, should_stop: Callable[[], bool] = lambda: False
) -> int:
    """Отправляет файл потоком RTP на групповой адрес. Возвращает число отправленных кадров."""
    frames = pcmu_frames(path)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, ttl)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)
    ssrc, seq, ts = random.getrandbits(32), random.getrandbits(16), random.getrandbits(32)
    start, sent = time.monotonic(), 0
    try:
        for i, f in enumerate(frames):
            if should_stop():
                break
            hdr = struct.pack(
                "!BBHII", 0x80, 0x80 if i == 0 else 0, seq & 0xFFFF, ts & 0xFFFFFFFF, ssrc
            )
            sock.sendto(hdr + f, (address, port))
            sent += 1
            seq += 1
            ts += 160
            delay = start + (i + 1) * 0.02 - time.monotonic()
            await asyncio.sleep(max(0.0, delay))
    finally:
        sock.close()
    return sent


# ---- запуск ---------------------------------------------------------------------------------


def _bump(
    engine: Engine, job_id: int, item_id: int | None, result: str, prev: str | None = None
) -> None:
    """Записать итог по адресату; prev — прежний итог при повторном вызове (счётчик снимается)."""
    with Session(engine) as db:
        if item_id is not None:
            db.execute(update(PageItem).where(PageItem.id == item_id).values(result=result))
        if prev in COUNTERS:
            col = getattr(PageJob, prev)
            db.execute(update(PageJob).where(PageJob.id == job_id).values({prev: col - 1}))
        if result in COUNTERS:
            col = getattr(PageJob, result)
            db.execute(update(PageJob).where(PageJob.id == job_id).values({result: col + 1}))
        db.commit()


def _finish(engine: Engine, job_id: int, status: str, error: str | None = None) -> None:
    with Session(engine) as db:
        job = db.get(PageJob, job_id)
        if job is not None:
            job.status, job.error, job.finished_at = status, error, clock.utcnow()
            db.commit()


def _cancelled(engine: Engine, job_id: int) -> bool:
    with Session(engine) as db:
        return bool(db.scalar(select(PageJob.cancel_requested).where(PageJob.id == job_id)))


async def run_job(
    engine: Engine, job_id: int, ami_factory: Callable[[], Ami] | None = None
) -> None:
    def load() -> dict[str, Any] | None:
        with Session(engine) as db:
            job = db.get(PageJob, job_id)
            if job is None or job.status not in ("queued", "running"):
                return None
            job.status, job.started_at = "running", clock.utcnow()
            info: dict[str, Any] = {
                "mode": job.mode, "total": job.total,
                "duration": job.audience.get("duration_ms", 0) / 1000,
                "path": sound_base(db, job.sound_id) if job.sound_id else "",
                "repeat": max(1, job.repeat_count), "pause": max(1, job.repeat_pause),
                "pool": int(get_setting(db, "paging.sip_pool")),
                "timeout": int(get_setting(db, "paging.timeout")),
                "mc": (str(get_setting(db, "paging.multicast_address")),
                       int(get_setting(db, "paging.multicast_port")),
                       int(get_setting(db, "paging.multicast_ttl"))),
                "items": [(i.id, i.number) for i in db.scalars(
                    select(PageItem).where(PageItem.job_id == job_id).order_by(PageItem.id))],
            }  # fmt: skip
            db.commit()
            return info

    info = await asyncio.to_thread(load)
    if info is None:
        return
    if not os.path.exists(info["path"] + ".wav"):
        await asyncio.to_thread(_finish, engine, job_id, "failed", "Голосовой файл не найден")
        return
    stop = asyncio.Event()

    async def watch() -> None:
        while not stop.is_set():
            if await asyncio.to_thread(_cancelled, engine, job_id):
                stop.set()
            await asyncio.sleep(1)

    watcher = asyncio.create_task(watch())
    try:
        if info["mode"] == "multicast":
            addr, port, ttl = info["mc"]
            for n in range(info["repeat"]):
                if n and await _pause(stop, info["pause"]):
                    break
                await send_multicast(info["path"] + ".wav", addr, port, ttl, stop.is_set)
        else:
            await _run_sip(engine, job_id, info, stop, ami_factory)
        status = "cancelled" if stop.is_set() else "done"
        await asyncio.to_thread(_finish, engine, job_id, status)
    except AmiError as e:
        await asyncio.to_thread(_finish, engine, job_id, "failed", str(e))
    except Exception as e:
        log.exception("Ошибка оповещения %s", job_id)
        await asyncio.to_thread(_finish, engine, job_id, "failed", f"Ошибка: {e}")
    finally:
        stop.set()
        watcher.cancel()


async def _pause(stop: asyncio.Event, seconds: float) -> bool:
    """Пауза между повторами; True, если за это время оповещение остановили."""
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except TimeoutError:
        return False
    return True


def _unanswered(engine: Engine, job_id: int) -> list[tuple[int, str, str | None]]:
    with Session(engine) as db:
        rows = db.scalars(
            select(PageItem)
            .where(PageItem.job_id == job_id, PageItem.result.in_(("busy", "no_answer", "failed")))
            .order_by(PageItem.id)
        )
        return [(i.id, i.number, i.result) for i in rows]


async def _run_sip(
    engine: Engine,
    job_id: int,
    info: dict[str, Any],
    stop: asyncio.Event,
    ami_factory: Callable[[], Ami] | None,
) -> None:
    ami = ami_factory() if ami_factory else Ami(*settings_from_env())
    await ami.connect()
    sem = asyncio.Semaphore(max(1, info["pool"]))
    timeout = info["timeout"]

    async def one(item_id: int, number: str, prev: str | None = None) -> None:
        async with sem:
            if stop.is_set():
                if prev is None:
                    await asyncio.to_thread(_bump, engine, job_id, item_id, "skipped")
                return
            try:
                res = await ami.originate(
                    timeout + 5, Channel=f"PJSIP/{number}", Context="nodus-page", Exten="s",
                    Priority="1", CallerID='"Оповещение" <paging>', Timeout=timeout * 1000,
                    Variable=[f"NODUS_SOUND={info['path']}", *AUTO_ANSWER],
                )  # fmt: skip
            except AmiError:
                res = "failed"
            await asyncio.to_thread(_bump, engine, job_id, item_id, res, prev)
            if res == "answered":  # канал занят, пока проигрывается сообщение
                await asyncio.sleep(info["duration"] + 1.5)

    try:
        await asyncio.gather(*(one(i, n) for i, n in info["items"]))
        for _ in range(info.get("repeat", 1) - 1):  # повтор: только кто не ответил
            if await _pause(stop, info.get("pause", 30)):
                break
            retry = await asyncio.to_thread(_unanswered, engine, job_id)
            if not retry:
                break
            await asyncio.gather(*(one(i, n, p) for i, n, p in retry))
    finally:
        await ami.close()


async def paging_loop(engine: Engine, every: float = 2.0) -> None:
    """Берёт из очереди запуски оповещения и выполняет их по одному."""

    def recover() -> None:
        with Session(engine) as db:
            for job in db.scalars(select(PageJob).where(PageJob.status == "running")):
                job.status, job.error = "failed", "Служба была перезапущена во время оповещения"
                job.finished_at = clock.utcnow()
            db.commit()

    await asyncio.to_thread(recover)
    while True:

        def next_job() -> int | None:
            with Session(engine) as db:
                return db.scalar(
                    select(PageJob.id)
                    .where(PageJob.status == "queued")
                    .order_by(PageJob.priority.desc(), PageJob.id)
                    .limit(1)
                )

        job_id = await asyncio.to_thread(next_job)
        if job_id is None:
            await asyncio.sleep(every)
            continue
        await run_job(engine, job_id)
