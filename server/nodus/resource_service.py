"""Слежение за памятью и открытыми файлами служб станции.

Служба AGI раз в `resources.interval_seconds` читает /proc для портала (nodus), самой себя
(nodus-agi), Asterisk и PostgreSQL, пишет замеры в таблицу и открывает события: память выше
порога, быстрый рост за сутки (признак утечки), слишком много открытых файлов. Чтение /proc не
требует прав root для памяти; число файлов чужих процессов может быть недоступно, тогда оно
не показывается.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess  # noqa: S404
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from nodus import clock, events_service
from nodus.models import ResourceSample
from nodus.settings_store import get_setting

SERVICES = {
    "nodus": ("Портал и API", "nodus"),
    "agi": ("Служба AGI", "nodus-agi"),
    "asterisk": ("Asterisk", "asterisk"),
    "postgres": ("PostgreSQL", "postgresql"),
}
PROC = "/proc"
MIN_GROWTH_SPAN_H = 6.0
WARMUP_MIN = 15  # минут после перезапуска, не учитываемых в росте памяти


def read_proc(pid: int, proc: str = PROC) -> dict[str, int | None] | None:
    """Память (КБ), потоки и число открытых файлов процесса; None — процесса нет."""
    base = Path(proc) / str(pid)
    try:
        text = (base / "status").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    rss = re.search(r"^VmRSS:\s+(\d+)\s+kB", text, re.M)
    thr = re.search(r"^Threads:\s+(\d+)", text, re.M)
    if rss is None:
        return None
    try:
        fds: int | None = len(os.listdir(base / "fd"))
    except OSError:
        fds = None
    return {"rss_kb": int(rss.group(1)), "threads": int(thr.group(1)) if thr else None,
            "fds": fds}  # fmt: skip


def main_pid(unit: str) -> int | None:
    systemctl = shutil.which("systemctl")
    if not systemctl:
        return None
    try:
        out = subprocess.run(  # noqa: S603
            [systemctl, "show", "-p", "MainPID", "--value", unit],
            capture_output=True, text=True, timeout=5, check=False,
        ).stdout.strip()  # fmt: skip
        pid = int(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return pid or None


def find_pids() -> dict[str, int]:
    """PID служб станции. Сама служба AGI берётся по os.getpid()."""
    pids: dict[str, int] = {}
    for key, (_title, unit) in SERVICES.items():
        pid = os.getpid() if key == "agi" else main_pid(unit)
        if pid:
            pids[key] = pid
    return pids


def take(db: Session, pids: dict[str, int], proc: str = PROC) -> int:
    n = 0
    for service, pid in pids.items():
        data = read_proc(pid, proc)
        if data is None:
            continue
        db.add(ResourceSample(service=service, rss_kb=int(data["rss_kb"] or 0),
                              fds=data["fds"], threads=data["threads"]))  # fmt: skip
        n += 1
    return n


def purge(db: Session) -> None:
    cutoff = clock.utcnow() - timedelta(days=int(get_setting(db, "resources.keep_days")))
    db.execute(delete(ResourceSample).where(ResourceSample.ts < cutoff))


def after_restart(samples: list[tuple[Any, int]]) -> list[tuple[Any, int]]:
    """Замеры после последнего перезапуска службы, без разогрева.

    Перезапуск виден как резкое падение занятой памяти (больше чем на пятую часть). После него
    служба «разогревается»: например, AGI через минуту грузит модель расшифровки речи, и память
    ступенькой растёт на сотни МБ. Эта ступенька — не утечка, поэтому рост считаем с WARMUP_MIN
    минут после перезапуска.
    """
    cut = 0
    for i in range(1, len(samples)):
        if samples[i][1] < samples[i - 1][1] * 0.8:
            cut = i
    if cut == 0:
        return samples
    start = samples[cut][0] + timedelta(minutes=WARMUP_MIN)
    return [x for x in samples[cut:] if x[0] >= start]


def growth_mb_day(samples: list[tuple[Any, int]]) -> float | None:
    """Рост памяти, МБ в сутки, по замерам [(время, КБ)] за окно. None — данных мало."""
    samples = after_restart(samples)
    if len(samples) < 12:
        return None
    k = max(3, len(samples) // 6)
    first, last = samples[:k], samples[-k:]
    span = (last[-1][0] - first[0][0]).total_seconds() / 3600
    if span < MIN_GROWTH_SPAN_H:
        return None
    a = sum(v for _, v in first) / len(first)
    b = sum(v for _, v in last) / len(last)
    mid_t = (first[len(first) // 2][0], last[len(last) // 2][0])
    hours = max((mid_t[1] - mid_t[0]).total_seconds() / 3600, 1e-6)
    return float((b - a) / 1024 / hours * 24)


def window(db: Session, service: str, hours: int = 24) -> list[tuple[Any, int]]:
    since = clock.utcnow() - timedelta(hours=hours)
    rows = db.execute(
        select(ResourceSample.ts, ResourceSample.rss_kb)
        .where(ResourceSample.service == service, ResourceSample.ts >= since)
        .order_by(ResourceSample.ts)
    )  # fmt: skip
    return [(t, int(v)) for t, v in rows]


def check(db: Session) -> None:
    """События: память выше порога, быстрый рост, много открытых файлов."""
    warn_kb = int(get_setting(db, "resources.rss_warn_mb")) * 1024
    grow_limit = float(get_setting(db, "resources.growth_mb_day"))
    fds_warn = int(get_setting(db, "resources.fds_warn"))
    for service, (title, _unit) in SERVICES.items():
        last = db.scalar(select(ResourceSample).where(ResourceSample.service == service)
                         .order_by(ResourceSample.id.desc()).limit(1))  # fmt: skip
        if last is None:
            continue
        if last.rss_kb > warn_kb:
            events_service.emit(db, "resources", "memory_high",
                                f"{title}: занято {last.rss_kb // 1024} МБ памяти "
                                f"(порог {warn_kb // 1024} МБ)", level="warning",
                                dedupe_key=service, recovery_managed=True)  # fmt: skip
        else:
            events_service.resolve(db, "memory_high", service)
        g = growth_mb_day(window(db, service))
        if g is not None and g > grow_limit:
            events_service.emit(db, "resources", "memory_growth",
                                f"{title}: память растёт примерно на {g:.0f} МБ в сутки — "
                                "возможна утечка", level="warning", dedupe_key=service,
                                details={"mb_per_day": round(g)},
                                recovery_managed=True)  # fmt: skip
        else:
            events_service.resolve(db, "memory_growth", service)
        if last.fds is not None and last.fds > fds_warn:
            events_service.emit(
                db,
                "resources",
                "fds_high",
                f"{title}: открыто {last.fds} файлов и соединений (порог {fds_warn})",
                level="warning",
                dedupe_key=service,
                recovery_managed=True,
            )
        else:
            events_service.resolve(db, "fds_high", service)


def report(db: Session, hours: int = 24) -> list[dict[str, Any]]:
    out = []
    for service, (title, _unit) in SERVICES.items():
        pts = window(db, service, hours)
        last = db.scalar(select(ResourceSample).where(ResourceSample.service == service)
                         .order_by(ResourceSample.id.desc()).limit(1))  # fmt: skip
        step = max(1, len(pts) // 48)
        g = growth_mb_day(window(db, service, 24))
        out.append({
            "service": service, "title": title,
            "rss_mb": round(last.rss_kb / 1024, 1) if last else None,
            "fds": last.fds if last else None, "threads": last.threads if last else None,
            "at": last.ts.isoformat() if last else None,
            "growth_mb_day": round(g, 1) if g is not None else None,
            "series": [{"t": t.isoformat(), "mb": round(v / 1024, 1)} for t, v in pts[::step]],
        })  # fmt: skip
    return out


def count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(ResourceSample)) or 0
