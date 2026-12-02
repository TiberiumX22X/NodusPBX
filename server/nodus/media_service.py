"""Музыка на удержании и системные сообщения (неверный номер, занято, ошибка набора).

Файлы — те же голосовые файлы, что у меню и оповещения (sound_files, папка ivr.sounds_dir).
Музыка: список воспроизведения (moh_tracks). NodusPBX кладёт в папку <ivr.sounds_dir>/moh
ссылки 01.wav, 02.wav… на выбранные файлы; Asterisk играет класс «default» из этой папки
(deploy/asterisk/musiconhold.conf.tpl) и перечитывает её по AMI-команде ModuleLoad
res_musiconhold. Пока музыки нет, в папке лежит секунда тишины: пустой класс отключает модуль.
Сообщения: если файл выбран, Asterisk проигрывает его вместо стандартного сигнала.
"""

from __future__ import annotations

import asyncio
import logging
import os
import wave
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import sound_pack as sp
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.callplan import UNALLOCATED
from nodus.models import MohTrack, SoundFile
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.media")
MESSAGES = {
    "invalid_number": "messages.invalid_number_sound_id",
    "busy": "messages.busy_sound_id",
    "error": "messages.error_sound_id",
}
PACK_MESSAGES = {k: v.replace("_sound_id", "_pack") for k, v in MESSAGES.items()}
MAX_TRACKS = 50


def sounds_dir(db: Session) -> str:
    return str(get_setting(db, "ivr.sounds_dir")).rstrip("/")


def moh_dir(db: Session) -> str:
    return sounds_dir(db) + "/moh"


def tracks(db: Session) -> list[int]:
    return list(db.scalars(select(MohTrack.sound_id).order_by(MohTrack.position, MohTrack.id)))


def pack_tracks(db: Session) -> list[str]:
    v = get_setting(db, "moh.pack_tracks")
    return [str(x) for x in v] if isinstance(v, list) else []


def sound_base(db: Session, sound_id: int | None) -> str:
    """Путь к файлу без расширения; пусто, если не задан или файла нет на диске."""
    if not sound_id:
        return ""
    base = f"{sounds_dir(db)}/{sound_id}"
    return base if os.path.exists(base + ".wav") else ""


def messages(db: Session) -> dict[str, int]:
    return {k: int(get_setting(db, key) or 0) for k, key in MESSAGES.items()}


def message_packs(db: Session) -> dict[str, str]:
    return {k: str(get_setting(db, key) or "") for k, key in PACK_MESSAGES.items()}


def message_base(db: Session, key: str, own_id: int) -> str:
    """Путь сообщения: свой файл, если выбран, иначе звук языкового пакета."""
    from nodus.sound_library import selected

    override = selected(db, key)
    if override is not None:
        return override
    path = sound_base(db, own_id)
    if path:
        return path
    return sp.resolve(db, message_packs(db)[key])[0]


def usages(db: Session, sound_id: int) -> list[str]:
    """Где звук используется как музыка или системное сообщение."""
    out = []
    if sound_id in tracks(db):
        out.append("музыка на удержании")
    titles = {"invalid_number": "сообщение «неверный номер»", "busy": "сообщение «занято»",
              "error": "сообщение «ошибка набора»"}  # fmt: skip
    for k, sid in messages(db).items():
        if sid == sound_id:
            out.append(titles[k])
    from nodus.sound_library import choices, events

    labels = {e["key"]: e["label"] for e in events()}
    out += [labels.get(k, k) for k, v in choices(db).items() if v == f"own:{sound_id}"]
    return out


def sync_moh_dir(db: Session) -> int:
    """Пересобирает папку музыки: ссылки на выбранные файлы по порядку. Возвращает число файлов."""
    base = sounds_dir(db)
    target = moh_dir(db)
    os.makedirs(target, mode=0o2775, exist_ok=True)
    for name in os.listdir(target):
        p = os.path.join(target, name)
        if os.path.islink(p) or name.endswith(".wav"):
            os.remove(p)
    n = 0
    for sid in tracks(db):
        src = f"{base}/{sid}.wav"
        if not os.path.exists(src):
            continue  # файла нет на диске: пропускаем
        n += 1
        os.symlink(f"../{sid}.wav", f"{target}/{n:02d}.wav")
    for name in pack_tracks(db):
        f = sp.resolve(db, name)[1]
        if f is None or f.suffix.lower() != ".wav":
            continue  # звука нет в пакете: пропускаем
        n += 1
        os.symlink(str(f), f"{target}/{n:02d}.wav")
    if n == 0:
        write_silence(f"{target}/00-silence.wav")
    return n


def write_silence(path: str) -> None:
    """Секунда тишины: пока музыки нет, класс не пуст и res_musiconhold остаётся включённым."""
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000)


async def _reload() -> None:
    """Загружает res_musiconhold (он выключается при пустой папке на старте) и перечитывает."""
    ami = Ami(*settings_from_env())
    await ami.connect()
    try:
        results = []
        for load_type in ("load", "reload"):
            res = await ami.action("ModuleLoad", Module="res_musiconhold.so", LoadType=load_type)
            results.append(res)
        if not any(r.get("Response") == "Success" for r in results):
            raise AmiError(results[-1].get("Message", "Asterisk не принял загрузку музыки"))
    finally:
        await ami.close()


def reload_moh() -> bool:
    """Просит Asterisk перечитать музыку. False — не вышло (Asterisk не работает, нет доступа)."""
    try:
        asyncio.run(_reload())
        return True
    except (AmiError, OSError, RuntimeError) as e:
        log.warning("Не удалось перечитать музыку на удержании: %s", e)
        return False


def attach_messages(db: Session, plan: dict[str, Any], *, internal_caller: bool) -> None:
    """Добавляет в план пути сообщений: msg (при отказе, только своим абонентам) и msg_busy."""
    ids = messages(db)
    from nodus.sound_library import selected

    for key in ("conf_pin", "conf_invalid_pin", "vm_beep", "queue_welcome"):
        plan["msg_" + key] = selected(db, key) or ""
    if plan.get("action") == "reject":
        if not internal_caller:
            return
        reason = plan.get("reason", "")
        if reason.startswith("Антифрод"):
            return
        from nodus.sound_library import selected

        specific = (
            "forbidden"
            if "прав" in reason.lower()
            else "no_route"
            if "маршрут" in reason.lower()
            else ""
        )
        key = "invalid_number" if reason in UNALLOCATED else "error"
        if specific and selected(db, specific) is not None:
            plan["msg"] = selected(db, specific)
            return
        path = message_base(db, key, ids[key])
        if path:
            plan["msg"] = path
    elif plan.get("action") in ("dial", "queue"):
        from nodus.sound_library import selected

        for key in (
            "no_answer",
            "unavailable",
            "queue_welcome",
            "queue_timeout",
            "conf_pin",
            "conf_invalid_pin",
            "vm_beep",
        ):
            plan["msg_" + key] = selected(db, key) or ""
        path = message_base(db, "busy", ids["busy"])
        if path:
            plan["msg_busy"] = path


def sound_exists(db: Session, sound_id: int) -> bool:
    return db.get(SoundFile, sound_id) is not None
