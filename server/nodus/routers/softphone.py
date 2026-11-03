"""Софтфон диспетчера в браузере (WebRTC).

Браузер не подключается к Asterisk напрямую: WebSocket идёт через портал, который проверяет
вход и право диспетчера и пересылает кадры на WebSocket Asterisk (только localhost).
Так не нужны отдельный порт и отдельный сертификат: работает под HTTPS портала.
"""

from __future__ import annotations

import asyncio
import logging
import os

from fastapi import APIRouter, Depends, HTTPException, WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session
from websockets.asyncio.client import connect

from nodus.audit import write_audit
from nodus.deps import Ctx, get_engine, require_permission, resolve
from nodus.models import Extension, ExtensionSecret
from nodus.routers.ws import origin_ok
from nodus.security import decrypt
from nodus.settings_store import get_setting

router = APIRouter(tags=["softphone"])
log = logging.getLogger("nodus.softphone")
use = require_permission("dispatcher.use")
MAX_FRAME = 1_000_000


def asterisk_ws_url() -> str:
    return os.environ.get("NODUS_ASTERISK_WS", "ws://127.0.0.1:8088/ws")


@router.get("/api/softphone/extensions")
def extensions(ctx: Ctx = Depends(use)) -> list[dict[str, str]]:
    """Добавочные, помеченные как «телефон в браузере»."""
    rows = ctx.db.scalars(
        select(Extension)
        .where(Extension.is_deleted.is_(False), Extension.status == "active",
               Extension.webrtc.is_(True))
        .order_by(Extension.number)
    )  # fmt: skip
    return [{"number": e.number, "name": e.name} for e in rows]


@router.get("/api/softphone/config")
def config(ext: str, ctx: Ctx = Depends(use)) -> dict[str, str]:
    """Данные для входа софтфона. Пароль выдаётся только для «браузерных» добавочных."""
    e = ctx.db.scalar(
        select(Extension).where(
            Extension.number == ext, Extension.is_deleted.is_(False),
            Extension.status == "active", Extension.webrtc.is_(True),
        )
    )  # fmt: skip
    secret = None
    if e is not None:
        secret = ctx.db.scalar(select(ExtensionSecret).where(ExtensionSecret.extension_id == e.id))
    if e is None or secret is None:
        raise HTTPException(404, "Это не «телефон в браузере»: включите его в карточке добавочного")
    write_audit(ctx.db, "softphone_login", user_id=ctx.user.id, object_type="extension",
                object_id=e.id, details={"number": e.number}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {
        "number": e.number,
        "name": e.name,
        "password": decrypt(secret.secret_value),
        "realm": str(get_setting(ctx.db, "asterisk.realm")),
    }


def _allowed(engine, ws: WebSocket) -> bool:  # noqa: ANN001
    with Session(engine) as db:
        _, perms = resolve(ws, db)
        return "dispatcher.use" in perms


@router.websocket("/api/softphone/ws")
async def proxy(ws: WebSocket) -> None:
    if not origin_ok(ws.headers.get("origin"), ws.headers.get("host")):
        await ws.close(code=4403)
        return
    try:
        ok = await asyncio.to_thread(_allowed, get_engine(), ws)
    except HTTPException:
        await ws.close(code=4401)
        return
    if not ok:
        await ws.close(code=4403)
        return
    try:
        up = await connect(asterisk_ws_url(), subprotocols=["sip"], max_size=MAX_FRAME,
                           open_timeout=5)  # fmt: skip
    except Exception:  # noqa: BLE001
        log.warning("WebSocket Asterisk недоступен")
        await ws.close(code=4503)
        return
    await ws.accept(subprotocol="sip")

    async def down() -> None:  # браузер → Asterisk
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                return
            data = msg.get("text") if msg.get("text") is not None else msg.get("bytes")
            if data is not None:
                await up.send(data)

    async def upward() -> None:  # Asterisk → браузер
        async for data in up:
            if isinstance(data, str):
                await ws.send_text(data)
            else:
                await ws.send_bytes(data)

    tasks = [asyncio.create_task(down()), asyncio.create_task(upward())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        await up.close()
        try:
            await ws.close()
        except RuntimeError:
            pass
