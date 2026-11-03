"""Приём загружаемых файлов: чтение потоком с остановкой на пределе, без раздувания памяти."""

from __future__ import annotations

from fastapi import HTTPException, Request


async def read_limited(request: Request, limit: int, human: str) -> bytes:
    size = int(request.headers.get("content-length") or 0)
    if size > limit:
        raise HTTPException(413, f"Файл больше {human}")
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise HTTPException(413, f"Файл больше {human}")
    return bytes(buf)
