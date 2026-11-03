"""Дампы падений Asterisk для портала: состояние сбора, список, текст трассировки.

Сами дампы читает только root; портал видит имена, размеры и текст трассировки (.bt.txt),
который перед выдачей очищается от паролей и ключей. Включает и выключает сбор помощник root
(действия cores-on и cores-off), см. nodus.cores_apply.
"""

from __future__ import annotations

import re
import shutil
from datetime import UTC, datetime
from typing import Any

from nodus import cores_apply as ca

NAME = re.compile(r"core\.[A-Za-z0-9_-]{1,40}\.\d{1,10}\.\d{1,12}")


class CoresError(Exception):
    def __init__(self, message: str, status: int = 404) -> None:
        super().__init__(message)
        self.status = status


def listing() -> list[dict[str, Any]]:
    d = ca.core_dir()
    out: list[dict[str, Any]] = []
    try:
        names = sorted(p.name for p in d.iterdir())
    except OSError:
        return out
    for name in names:
        if not NAME.fullmatch(name):
            continue
        try:
            st = (d / name).stat()
        except OSError:
            continue
        out.append({
            "name": name, "size": st.st_size,
            "at": datetime.fromtimestamp(st.st_mtime, UTC).isoformat(),
            "trace": (d / (name + ca.SUFFIX)).is_file(),
        })  # fmt: skip
    return sorted(out, key=lambda i: i["at"], reverse=True)


def status() -> dict[str, Any]:
    return {
        "enabled": ca.enabled(),
        "gdb": shutil.which("gdb") is not None,
        "keep": ca.KEEP,
        "items": listing(),
    }


def trace_text(name: str) -> str:
    """Текст трассировки дампа; пароли и ключи вычищены."""
    from nodus.support_report import scrub  # noqa: PLC0415 — отчёт сам использует этот модуль

    if not NAME.fullmatch(name):
        raise CoresError("Неверное имя дампа")
    path = ca.core_dir() / (name + ca.SUFFIX)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise CoresError("Трассировка ещё не снята или её нет") from e
    return scrub(text)


def traces(limit: int = 3) -> dict[str, str]:
    """Трассировки последних дампов для отчёта поддержки: {имя файла: текст}."""
    out: dict[str, str] = {}
    for item in listing()[:limit]:
        if item["trace"]:
            out[item["name"] + ca.SUFFIX] = trace_text(item["name"])
    return out
