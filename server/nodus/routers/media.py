"""Музыка на удержании и системные сообщения."""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from nodus import media_service as ms
from nodus import sound_pack as sp
from nodus.ami import Ami, AmiError, settings_from_env
from nodus.deps import Ctx
from nodus.models import Extension, MohTrack, Setting, SoundFile
from nodus.paging_service import AUTO_ANSWER
from nodus.routers.callflow import _audit, edit
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api", tags=["media"])


class MohIn(BaseModel):
    sound_ids: list[int] = Field(default_factory=list, max_length=ms.MAX_TRACKS)
    pack_tracks: list[str] | None = Field(default=None, max_length=ms.MAX_TRACKS)


class MessagesIn(BaseModel):
    invalid_number: int | None = None
    busy: int | None = None
    error: int | None = None


def _names(ctx: Ctx, ids: list[int]) -> dict[int, str]:
    rows = ctx.db.execute(select(SoundFile.id, SoundFile.name).where(SoundFile.id.in_(ids)))
    return {r[0]: r[1] for r in rows}


def _check_sounds(ctx: Ctx, ids: list[int]) -> None:
    if set(ids) - set(_names(ctx, ids)):
        raise HTTPException(422, "В списке есть несуществующий голосовой файл")


@router.get("/moh")
def get_moh(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    ids = ms.tracks(ctx.db)
    names = _names(ctx, ids)
    return {
        "sound_ids": ids,
        "pack_tracks": ms.pack_tracks(ctx.db),
        "tracks": [{"id": i, "name": names.get(i, "")} for i in ids],
        "dir": ms.moh_dir(ctx.db),
    }


@router.put("/moh")
def set_moh(body: MohIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    if len(set(body.sound_ids)) != len(body.sound_ids):
        raise HTTPException(422, "Один файл нельзя добавить в список дважды")
    _check_sounds(ctx, body.sound_ids)
    old = ms.tracks(ctx.db)
    old_pack = ms.pack_tracks(ctx.db)
    new_pack = old_pack if body.pack_tracks is None else body.pack_tracks
    if len(set(new_pack)) != len(new_pack):
        raise HTTPException(422, "Один звук нельзя добавить в список дважды")
    for name in new_pack:
        f = sp.resolve(ctx.db, name)[1]
        if f is None or f.suffix.lower() != ".wav":
            raise HTTPException(422, f"Звук «{name}» нельзя использовать: нет в пакете или не wav")
    ctx.db.execute(
        update(Setting)
        .where(Setting.key == "moh.pack_tracks")
        .values(value=new_pack, updated_by=ctx.user.id)
    )
    ctx.db.execute(delete(MohTrack))
    ctx.db.flush()
    for pos, sid in enumerate(body.sound_ids, start=1):
        ctx.db.add(MohTrack(sound_id=sid, position=pos))
    try:
        files = ms.sync_moh_dir(ctx.db)
    except OSError as e:
        ctx.db.rollback()
        raise HTTPException(500, f"Не удалось обновить папку музыки {ms.moh_dir(ctx.db)}") from e
    _audit(
        ctx,
        "moh_changed",
        "moh",
        None,
        {"old": old, "new": body.sound_ids, "old_pack": old_pack, "new_pack": new_pack},
    )
    ctx.db.commit()
    reloaded = ms.reload_moh()
    return {**get_moh(ctx), "files": files, "reloaded": reloaded}


@router.get("/system-messages")
def get_messages(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return ms.messages(ctx.db)


@router.put("/system-messages")
def set_messages(body: MessagesIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    old = ms.messages(ctx.db)
    new = {k: (getattr(body, k) or 0) for k in ms.MESSAGES}
    _check_sounds(ctx, [v for v in new.values() if v])
    for k, key in ms.MESSAGES.items():
        ctx.db.execute(
            update(Setting).where(Setting.key == key).values(value=new[k], updated_by=ctx.user.id)
        )
    _audit(ctx, "system_messages_changed", "messages", None, {"old": old, "new": new})
    ctx.db.commit()
    return new


class PackMessagesIn(BaseModel):
    invalid_number: str = ""
    busy: str = ""
    error: str = ""


@router.get("/sound-pack/sounds")
def pack_sounds(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Звуки загруженного пакета, подходящие по смыслу и уже выбранные для сообщений."""
    return {
        "installed": bool(sp.status(ctx.db)["installed"]),
        "names": sp.names(ctx.db),
        "suggest": sp.suggestions(ctx.db),
        "wav_names": sp.wav_names(ctx.db),
        "suggest_moh": sp.moh_suggestions(ctx.db),
        "chosen": ms.message_packs(ctx.db),
    }


@router.put("/system-messages/pack")
def set_pack_messages(body: PackMessagesIn, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    old = ms.message_packs(ctx.db)
    new = {k: getattr(body, k).strip() for k in ms.PACK_MESSAGES}
    for name in new.values():
        if name and not sp.resolve(ctx.db, name)[1]:
            raise HTTPException(422, f"В языковом пакете нет звука «{name}»")
    for k, key in ms.PACK_MESSAGES.items():
        ctx.db.execute(
            update(Setting).where(Setting.key == key).values(value=new[k], updated_by=ctx.user.id)
        )
    _audit(ctx, "system_messages_pack_changed", "messages", None, {"old": old, "new": new})
    ctx.db.commit()
    return new


@router.get("/sound-pack/audio")
def pack_audio(name: str, ctx: Ctx = Depends(edit)) -> FileResponse:
    f = sp.resolve(ctx.db, name)[1]
    if f is None:
        raise HTTPException(404, "Нет такого звука в языковом пакете")
    return Response(preview_wav(f), media_type="audio/wav")


_last_test: dict[int, float] = {}
TEST_PAUSE_SECONDS = 5.0


class SoundTestIn(BaseModel):
    number: str = Field(min_length=1, max_length=32)
    sound_id: int | None = None
    pack: str = ""


@router.post("/sound-test")
def sound_test(body: SoundTestIn, ctx: Ctx = Depends(edit)) -> dict[str, str]:
    """Звонит на свой добавочный и проигрывает выбранный звук (для проверки на слух)."""
    ext = ctx.db.scalar(
        select(Extension).where(Extension.number == body.number, Extension.is_deleted.is_(False))
    )
    if ext is None:
        raise HTTPException(422, "Проверочный звонок возможен только на существующий добавочный")
    if body.sound_id:
        path = ms.sound_base(ctx.db, body.sound_id)
        label = f"файл №{body.sound_id}"
    else:
        path = sp.resolve(ctx.db, body.pack)[0]
        label = body.pack
    if not path:
        raise HTTPException(422, "Звук не найден на станции")
    now = time.monotonic()
    if now - _last_test.get(ctx.user.id, -1e9) < TEST_PAUSE_SECONDS:
        raise HTTPException(429, "Подождите несколько секунд перед следующей проверкой")
    _last_test[ctx.user.id] = now
    try:
        ok = asyncio.run(_originate(ext.number, path))
    except (AmiError, OSError, RuntimeError) as e:
        raise HTTPException(502, "Не удалось связаться с Asterisk для проверочного звонка") from e
    _audit(ctx, "sound_tested", "sound", body.sound_id, {"number": ext.number, "sound": label})
    ctx.db.commit()
    if not ok:
        raise HTTPException(502, "Asterisk не принял проверочный звонок")
    return {"status": f"Звоню на {ext.number}: поднимите трубку и прослушайте звук"}


async def _originate(number: str, path: str) -> bool:
    ami = Ami(*settings_from_env())
    await ami.connect()
    try:
        return await ami.originate_queued(
            Channel=f"PJSIP/{number}",
            Context="nodus-page",
            Exten="s",
            Priority="1",
            CallerID='"Проверка звука" <paging>',
            Timeout=30000,
            Variable=[f"NODUS_SOUND={path}", *AUTO_ANSWER],
        )
    finally:
        await ami.close()


# ---- языковой пакет звуков ---------------------------------------------------------------------


class LanguageIn(BaseModel):
    language: str = ""


@router.get("/sound-pack")
def pack_status(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    return {**sp.status(ctx.db), "ffmpeg": shutil.which("ffmpeg") is not None}


@router.post("/sound-pack", status_code=201)
async def pack_upload(request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Принимает архив tar.gz телом запроса и ставит его как русский пакет."""
    fd, path = tempfile.mkstemp(prefix="sound-pack-", suffix=".tar.gz")
    size = 0
    try:
        with os.fdopen(fd, "wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > sp.MAX_ARCHIVE_BYTES:
                    raise HTTPException(413, "Архив больше 300 МБ")
                f.write(chunk)
        if size == 0:
            raise HTTPException(422, "Пустой файл")
        try:
            st = sp.install(ctx.db, path)
        except sp.PackError as e:
            raise HTTPException(422, str(e)) from e
        except OSError as e:
            raise HTTPException(500, "Не удалось записать пакет в папку звуков") from e
    finally:
        os.unlink(path)
    _audit(ctx, "sound_pack_installed", "sound_pack", None, {"files": st["files"], "bytes": size})
    ctx.db.commit()
    return {**st, "ffmpeg": shutil.which("ffmpeg") is not None}


@router.delete("/sound-pack")
def pack_delete(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    if sp.language(ctx.db) == sp.LANG:
        raise HTTPException(409, "Пакет сейчас включён: сначала верните встроенные подсказки")
    sp.remove(ctx.db)
    _audit(ctx, "sound_pack_removed", "sound_pack", None, None)
    ctx.db.commit()
    return {**sp.status(ctx.db), "ffmpeg": shutil.which("ffmpeg") is not None}


@router.put("/sound-language")
def set_language(body: LanguageIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    lang = body.language.strip()
    if lang not in ("", sp.LANG):
        raise HTTPException(422, "Язык: встроенные подсказки или русский пакет")
    if lang and not sp.status(ctx.db)["installed"]:
        raise HTTPException(409, "Русский пакет не загружен")
    old = sp.language(ctx.db)
    ctx.db.execute(
        update(Setting)
        .where(Setting.key == "sounds.language")
        .values(value=lang, updated_by=ctx.user.id)
    )
    _audit(ctx, "sound_language_changed", "sound_pack", None, {"old": old, "new": lang})
    ctx.db.commit()
    return {**sp.status(ctx.db), "ffmpeg": shutil.which("ffmpeg") is not None}


# Единая библиотека: запросы не выполняют звонков и не запускают root-помощник.
def preview_wav(path, limit_seconds=120):
    import subprocess

    if path.suffix.lower() == ".wav":
        if path.stat().st_size > 10 * 1024 * 1024:
            raise HTTPException(422, "Файл слишком велик для прослушивания и копирования (10 МБ)")
        return path.read_bytes()
    tool = shutil.which("ffmpeg")
    if not tool:
        raise HTTPException(
            422, "Для прослушивания этого формата установите ffmpeg; используйте WAV"
        )
    raw = {
        ".ulaw": ["-f", "mulaw", "-ar", "8000", "-ac", "1"],
        ".alaw": ["-f", "alaw", "-ar", "8000", "-ac", "1"],
        ".sln": ["-f", "s16le", "-ar", "8000", "-ac", "1"],
        ".sln16": ["-f", "s16le", "-ar", "16000", "-ac", "1"],
    }.get(path.suffix.lower(), [])
    try:
        result = subprocess.run(  # noqa: S603 - resolved local file, no shell
            [
                tool,
                "-nostdin",
                "-protocol_whitelist",
                "file,pipe",
                "-v",
                "error",
                *raw,
                "-i",
                str(path),
                "-t",
                str(limit_seconds),
                "-ar",
                "8000",
                "-ac",
                "1",
                "-f",
                "wav",
                "pipe:1",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
        )  # noqa: S603
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(422, "Не удалось преобразовать звук в WAV") from exc
    import io
    import wave

    # У WAV из pipe неизвестная длина: пересобираем корректный заголовок.
    with wave.open(io.BytesIO(result.stdout)) as original:
        params = original.getparams()
        frames = original.readframes(8000 * limit_seconds)
    output = io.BytesIO()
    with wave.open(output, "wb") as converted:
        converted.setparams(params._replace(nframes=0))
        converted.writeframes(frames)
    return output.getvalue()


@router.get("/sound-library")
def sound_library(ctx: Ctx = Depends(edit)):
    from nodus import sound_library as lib

    assigned = lib.choices(ctx.db)
    for key in ms.MESSAGES:
        if key not in assigned:
            own, pack = ms.messages(ctx.db)[key], ms.message_packs(ctx.db)[key]
            assigned[key] = f"own:{own}" if own else "pack:" + pack if pack else ""
    items = lib.catalog(ctx.db)
    have = {item["value"] for item in items}
    return {
        "events": lib.events(),
        "periodic_seconds": get_setting(ctx.db, "sounds.periodic_seconds"),
        "items": items,
        "assignments": assigned,
        "missing": [
            {"key": k, "value": v}
            for k, v in assigned.items()
            if v and v != "silent" and v not in have
        ],
    }


class LibraryIn(BaseModel):
    periodic_seconds: int | None = Field(default=None, ge=15, le=600)
    assignments: dict[str, str] = Field(max_length=100)


@router.put("/sound-library")
def save_library(body: LibraryIn, ctx: Ctx = Depends(edit)):
    from nodus import sound_library as lib

    allowed = {e["key"]: e for e in lib.events()}
    for key, value in body.assignments.items():
        if key not in allowed:
            raise HTTPException(422, "Неизвестное событие")
        if value == "silent":
            if not allowed[key]["optional"]:
                raise HTTPException(422, "Для этого события отключение не предусмотрено")
        elif value.startswith("pack:"):
            if not sp.resolve(ctx.db, value[5:])[1]:
                raise HTTPException(422, "Файл отсутствует в пакете: " + value[5:])
        elif value.startswith("own:") and value[4:].isdigit():
            if not ms.sound_base(ctx.db, int(value[4:])):
                raise HTTPException(422, "Собственная запись отсутствует")
        elif value:
            raise HTTPException(422, "Недопустимое назначение звука")
    if body.periodic_seconds is not None:
        interval = ctx.db.scalar(select(Setting).where(Setting.key == "sounds.periodic_seconds"))
        interval.value = body.periodic_seconds
        interval.updated_by = ctx.user.id
    row = ctx.db.scalar(select(Setting).where(Setting.key == "sounds.assignments"))
    old = dict(row.value or {})
    row.value = {**old, **body.assignments}
    row.updated_by = ctx.user.id
    # Сброс старых трёх полей необходим, чтобы «По умолчанию» не вернул старое назначение.
    for key in ms.MESSAGES:
        if key in body.assignments:
            for setting_key, value in [(ms.MESSAGES[key], 0), (ms.PACK_MESSAGES[key], "")]:
                legacy = ctx.db.scalar(select(Setting).where(Setting.key == setting_key))
                legacy.value = value
    _audit(ctx, "sound_assignments_changed", "sounds", None, {"old": old, "new": row.value})
    ctx.db.commit()
    return sound_library(ctx)


@router.post("/sound-library/import", status_code=201)
async def import_library_sound(name: str, ctx: Ctx = Depends(edit)):
    from starlette.requests import Request as LocalRequest

    from nodus.routers.queues import upload_sound

    source = sp.resolve(ctx.db, name)[1]
    if source is None:
        raise HTTPException(404, "Файл отсутствует в пакете")
    data = preview_wav(source, 601)

    async def receive():
        return {"type": "http.request", "body": data, "more_body": False}

    request = LocalRequest({"type": "http", "method": "POST", "headers": []}, receive)
    return await upload_sound("Пакет: " + name, request, ctx)
