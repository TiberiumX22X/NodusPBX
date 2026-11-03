"""Голосовая почта: ящики добавочных, сообщения, прослушивание и удаление."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select

from nodus import clock
from nodus import voicemail_service as vs
from nodus.audit import write_audit
from nodus.deps import Ctx, require_any, require_permission
from nodus.models import Extension, SoundFile, VoicemailBox, VoicemailMessage

router = APIRouter(prefix="/api/voicemail", tags=["voicemail"])
listen = require_permission("voicemail.listen")
boxes_view = require_any("voicemail.listen", "extensions.edit")
boxes_edit = require_permission("extensions.edit")


def _ext(ctx: Ctx, ext_id: int) -> Extension:
    e = ctx.db.get(Extension, ext_id)
    if e is None or e.is_deleted:
        raise HTTPException(404, "Добавочный не найден")
    return e


@router.get("/boxes")
def boxes(ctx: Ctx = Depends(boxes_view)) -> list[dict[str, Any]]:
    by_ext = {b.extension_id: b for b in ctx.db.scalars(select(VoicemailBox))}
    counts = dict(ctx.db.execute(
        select(VoicemailMessage.extension_id, func.count()).group_by(VoicemailMessage.extension_id)
    ).all())  # fmt: skip
    new = dict(ctx.db.execute(
        select(VoicemailMessage.extension_id, func.count())
        .where(VoicemailMessage.listened_at.is_(None)).group_by(VoicemailMessage.extension_id)
    ).all())  # fmt: skip
    sounds = {s.id: s.name for s in ctx.db.scalars(select(SoundFile))}
    rows = []
    for e in ctx.db.scalars(
        select(Extension).where(Extension.is_deleted.is_(False)).order_by(Extension.number)
    ):
        b = by_ext.get(e.id)
        rows.append({
            "extension_id": e.id, "number": e.number, "name": e.name,
            "enabled": bool(b and b.enabled), "email": b.email if b else None,
            "attach": b.attach if b else True,
            "greeting_sound_id": b.greeting_sound_id if b else None,
            "greeting": sounds.get(b.greeting_sound_id) if b else None,
            "messages": counts.get(e.id, 0), "new": new.get(e.id, 0),
        })  # fmt: skip
    return rows


class BoxIn(BaseModel):
    enabled: bool
    email: str | None = None
    attach: bool = True
    greeting_sound_id: int | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if not v:
            return None
        if "@" not in v or len(v) > 255 or any(c in v for c in "\r\n ,;"):
            raise ValueError("Адрес электронной почты: один адрес вида имя@сервер")
        return v


@router.put("/boxes/{ext_id}")
def set_box(ext_id: int, body: BoxIn, ctx: Ctx = Depends(boxes_edit)) -> dict[str, str]:
    e = _ext(ctx, ext_id)
    if body.greeting_sound_id and ctx.db.get(SoundFile, body.greeting_sound_id) is None:
        raise HTTPException(422, "Голосового файла нет в библиотеке")
    box = ctx.db.scalar(select(VoicemailBox).where(VoicemailBox.extension_id == e.id))
    if box is None:
        box = VoicemailBox(extension_id=e.id)
        ctx.db.add(box)
    box.enabled, box.email, box.attach = body.enabled, body.email, body.attach
    box.greeting_sound_id = body.greeting_sound_id
    write_audit(ctx.db, "voicemail_box_changed", user_id=ctx.user.id, object_type="extension",
                object_id=e.id, details={"number": e.number, "enabled": body.enabled,
                                         "email": bool(body.email)}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "ok"}


def _view(m: VoicemailMessage, e: Extension) -> dict[str, Any]:
    return {
        "id": m.id, "extension_id": e.id, "number": e.number, "name": e.name,
        "caller": m.caller, "caller_name": m.caller_name, "seconds": m.seconds,
        "created_at": m.created_at.isoformat(), "new": m.listened_at is None,
        "emailed": m.emailed_at is not None, "email_error": m.email_error,
    }  # fmt: skip


@router.get("/messages")
def messages(
    ext: str = Query("", max_length=32),
    only_new: bool = False,
    limit: int = Query(100, ge=1, le=500),
    ctx: Ctx = Depends(listen),
) -> list[dict[str, Any]]:
    q = (select(VoicemailMessage, Extension)
         .join(Extension, Extension.id == VoicemailMessage.extension_id)
         .order_by(VoicemailMessage.id.desc()).limit(limit))  # fmt: skip
    if ext:
        q = q.where(Extension.number == ext)
    if only_new:
        q = q.where(VoicemailMessage.listened_at.is_(None))
    return [_view(m, e) for m, e in ctx.db.execute(q).all()]


def _msg(ctx: Ctx, mid: int) -> VoicemailMessage:
    m = ctx.db.get(VoicemailMessage, mid)
    if m is None:
        raise HTTPException(404, "Сообщение не найдено")
    return m


@router.get("/messages/{mid}/audio")
def audio(mid: int, download: bool = False, ctx: Ctx = Depends(listen)) -> FileResponse:
    m = _msg(ctx, mid)
    if not vs._inside(ctx.db, m.path) or not os.path.exists(m.path):
        raise HTTPException(404, "Файл сообщения не найден")
    if m.listened_at is None:
        m.listened_at = clock.utcnow()
        ctx.db.commit()
    name = f"voicemail-{mid}.wav" if download else None
    return FileResponse(m.path, media_type="audio/wav", filename=name)


@router.post("/messages/{mid}/unread")
def unread(mid: int, ctx: Ctx = Depends(listen)) -> dict[str, str]:
    m = _msg(ctx, mid)
    m.listened_at = None
    ctx.db.commit()
    return {"status": "ok"}


@router.delete("/messages/{mid}")
def remove(mid: int, ctx: Ctx = Depends(listen)) -> dict[str, str]:
    m = _msg(ctx, mid)
    write_audit(ctx.db, "voicemail_deleted", user_id=ctx.user.id, object_type="voicemail",
                object_id=m.id, details={"extension_id": m.extension_id, "caller": m.caller},
                ip=ctx.ip)  # fmt: skip
    vs.forget_file(m)
    ctx.db.delete(m)
    ctx.db.commit()
    return {"status": "deleted"}
