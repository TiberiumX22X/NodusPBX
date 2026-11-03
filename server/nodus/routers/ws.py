"""Живая лента для дашборда: состояние добавочных и звонков, число открытых событий.

Один WebSocket вместо опроса. Вход: сессия (cookie) или токен API; нужно право reports.view.
Защита от межсайтового перехвата: Origin, если браузер его прислал, должен совпадать с Host.
Сервер сам следит за сроком сессии и закрывает соединение, когда доступ пропал.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.exceptions import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus.deps import get_engine, resolve
from nodus.models import Event
from nodus.routers.monitor import snapshot

router = APIRouter(tags=["ws"])
log = logging.getLogger("nodus.ws")
INTERVAL = 2.0  # как часто смотрим в базу, секунд
RECHECK = 30.0  # как часто заново проверяем доступ
PING = 25.0
MAX_CLIENTS = 100
_clients = 0


def origin_ok(origin: str | None, host: str | None) -> bool:
    if not origin:  # не браузер (скрипт, CRM): защита от чужих страниц не нужна
        return True
    return bool(host) and urlparse(origin).netloc.lower() == host.lower()


def _stable(snap: dict[str, Any]) -> str:
    """Снимок без «секунд с начала звонка»: они меняются сами, клиент считает их по since."""
    calls = [{k: v for k, v in c.items() if k != "seconds"} for c in snap["calls"]]
    return json.dumps({**snap, "calls": calls}, sort_keys=True, ensure_ascii=False)


def _frame(engine: Any, last: dict[str, Any], want_events: bool) -> list[dict]:
    """Что изменилось с прошлого раза; last (ключ монитора и число событий) обновляется на месте."""
    out: list[dict] = []
    with Session(engine) as db:
        snap = snapshot(db)
        key = _stable(snap)
        if key != last.get("monitor"):
            last["monitor"] = key
            out.append({"type": "monitor", "data": snap})
        if want_events:
            n = db.scalar(select(func.count()).select_from(Event).where(
                Event.resolved_at.is_(None), Event.acknowledged_at.is_(None))) or 0  # fmt: skip
            if n != last.get("events"):
                last["events"] = n
                out.append({"type": "events", "open": n})
    return out


def _access(engine: Any, ws: WebSocket) -> set[str]:
    with Session(engine) as db:
        _, perms = resolve(ws, db)
        return perms


@router.websocket("/api/ws")
async def live(ws: WebSocket) -> None:
    global _clients
    if not origin_ok(ws.headers.get("origin"), ws.headers.get("host")):
        await ws.close(code=4403)
        return
    engine = get_engine()
    try:
        perms = await asyncio.to_thread(_access, engine, ws)
    except HTTPException:
        await ws.close(code=4401)
        return
    if "reports.view" not in perms:
        await ws.close(code=4403)
        return
    if _clients >= MAX_CLIENTS:
        await ws.close(code=4429)
        return
    _clients += 1
    await ws.accept()
    last: dict[str, Any] = {}
    since_check = since_ping = 0.0
    try:
        while True:
            frames = await asyncio.to_thread(_frame, engine, last, "audit.view" in perms)
            for f in frames:
                await ws.send_json(f)
            try:  # заодно слушаем клиента: так видно закрытие соединения и остановку сервера
                msg = await asyncio.wait_for(ws.receive(), timeout=INTERVAL)
                if msg["type"] == "websocket.disconnect":
                    return
            except TimeoutError:
                pass
            since_check += INTERVAL
            since_ping += INTERVAL
            if since_check >= RECHECK:
                since_check = 0.0
                try:
                    perms = await asyncio.to_thread(_access, engine, ws)
                except HTTPException:
                    await ws.close(code=4401)
                    return
                if "reports.view" not in perms:
                    await ws.close(code=4403)
                    return
            if since_ping >= PING:
                since_ping = 0.0
                await ws.send_json({"type": "ping"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        log.exception("Ошибка WebSocket")
    finally:
        _clients -= 1
