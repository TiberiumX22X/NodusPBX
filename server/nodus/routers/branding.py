"""Оформление портала: название в шапке (настройка «Название станции») и логотип.

Чтение открыто без входа: название и логотип нужны на странице входа и во вкладке браузера.
Менять может только тот, у кого есть право на настройки. Логотип хранится в БД; принимаются
только растровые картинки (PNG, JPEG, WebP, GIF, ICO) — тип определяется по содержимому, а не по
имени и не по заголовку запроса. SVG не принимается: в нём бывают скрипты.
"""

from __future__ import annotations

import hashlib
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nodus.audit import write_audit
from nodus.deps import Ctx, get_db, require_permission
from nodus.models import BrandLogo
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/branding", tags=["branding"])
edit = require_permission("settings.edit")
MAX_BYTES = 512 * 1024


def sniff(data: bytes) -> str | None:
    """Тип картинки по первым байтам."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"\x00\x00\x01\x00":
        return "image/x-icon"
    return None


def _logo(db: Session) -> BrandLogo | None:
    return db.scalar(select(BrandLogo).order_by(BrandLogo.id.desc()).limit(1))


def _view(db: Session) -> dict[str, Any]:
    logo = _logo(db)
    return {
        "name": str(get_setting(db, "station.name")),
        "has_logo": logo is not None,
        "version": logo.sha256[:12] if logo else None,
        "bytes": len(logo.content) if logo else 0,
    }


@router.get("")
def branding(db: Session = Depends(get_db)) -> dict[str, Any]:
    return _view(db)


@router.get("/logo")
def logo(db: Session = Depends(get_db)) -> Response:
    row = _logo(db)
    if row is None:
        raise HTTPException(404, "Логотип не загружен")
    return Response(
        row.content,
        media_type=row.content_type,
        headers={
            # адрес содержит версию (?v=), поэтому кэшировать можно надолго
            "Cache-Control": "public, max-age=86400",
            "ETag": f'"{row.sha256[:16]}"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": "inline",
        },
    )


@router.put("/logo")
async def upload_logo(request: Request, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    """Загрузка логотипа: картинка целиком в теле запроса, не больше 512 КБ."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Логотип больше 512 КБ")
    if not data:
        raise HTTPException(422, "Пустой файл")
    kind = sniff(bytes(data))
    if kind is None:
        raise HTTPException(
            422, "Нужна картинка PNG, JPEG, WebP, GIF или ICO (SVG не принимается)"
        )
    db = ctx.db
    db.execute(delete(BrandLogo))
    db.add(
        BrandLogo(
            content=bytes(data), content_type=kind,
            sha256=hashlib.sha256(data).hexdigest(), updated_by=ctx.user.id,
        )
    )  # fmt: skip
    write_audit(
        db, "branding_logo_set", user_id=ctx.user.id, object_type="setting",
        details={"type": kind, "bytes": len(data)}, ip=ctx.ip,
    )  # fmt: skip
    db.commit()
    return _view(db)


@router.delete("/logo")
def delete_logo(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    db = ctx.db
    db.execute(delete(BrandLogo))
    write_audit(db, "branding_logo_removed", user_id=ctx.user.id, object_type="setting", ip=ctx.ip)
    db.commit()
    return _view(db)
