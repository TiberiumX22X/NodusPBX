"""Выгрузка состояния станции для систем мониторинга: Prometheus (текст) и Zabbix (JSON).

Метрика — (имя, метки, значение). Один и тот же набор отдаётся в двух видах. Доступ — по токену
API с правом reports.view (заголовок Authorization: Bearer ...) или из сессии портала.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import alert_service, clock, disk_service, resource_service
from nodus import quality_service as qs
from nodus.models import Cdr, Event, Trunk, VoicemailMessage
from nodus.routers.monitor import snapshot

Metric = tuple[str, dict[str, str], float]
HELP = {
    "nodus_extensions": ("Добавочные по состоянию (online, busy, offline, disabled)", "gauge"),
    "nodus_registrations": ("Регистраций телефонов", "gauge"),
    "nodus_calls_active": ("Разговоров сейчас", "gauge"),
    "nodus_calls_today": ("Звонков за сегодня", "counter"),
    "nodus_calls_missed_today": ("Пропущенных за сегодня", "counter"),
    "nodus_trunk_up": ("Линия отвечает на проверку (1) или нет (0)", "gauge"),
    "nodus_events_open": ("Открытых событий по уровню", "gauge"),
    "nodus_disk_used_percent": ("Занято на разделе, %", "gauge"),
    "nodus_alerts_active": ("Идущих аварийных тревог", "gauge"),
    "nodus_voicemail_new": ("Непрослушанных голосовых сообщений", "gauge"),
    "nodus_quality_bad_calls_1h": ("Звонков с плохим качеством связи за час", "gauge"),
    "nodus_process_rss_bytes": ("Память службы станции (RSS), байт", "gauge"),
    "nodus_process_open_fds": ("Открытых файлов и соединений у службы", "gauge"),
    "nodus_process_threads": ("Потоков у службы", "gauge"),
    "nodus_up": ("Портал станции отвечает", "gauge"),
}


def collect(db: Session) -> list[Metric]:
    out: list[Metric] = [("nodus_up", {}, 1.0)]
    snap = snapshot(db)
    s = snap["summary"]
    states = {"online": 0, "busy": 0, "offline": 0, "disabled": 0}
    for e in snap["extensions"]:
        states[e["state"]] = states.get(e["state"], 0) + 1
    out += [("nodus_extensions", {"state": k}, float(v)) for k, v in states.items()]
    out += [
        ("nodus_registrations", {}, float(s["registrations"])),
        ("nodus_calls_active", {}, float(s["calls_now"])),
        ("nodus_calls_today", {}, float(s["calls_today"])),
        ("nodus_calls_missed_today", {}, float(s["missed_today"])),
    ]
    for t in db.scalars(select(Trunk).where(Trunk.is_deleted.is_(False), Trunk.enabled.is_(True))):
        if t.last_check_ok is not None:
            out.append(("nodus_trunk_up", {"trunk": t.name}, 1.0 if t.last_check_ok else 0.0))
    for lvl in ("error", "warning", "info"):
        n = db.scalar(select(func.count()).select_from(Event).where(
            Event.resolved_at.is_(None), Event.level == lvl)) or 0  # fmt: skip
        out.append(("nodus_events_open", {"level": lvl}, float(n)))
    for d in disk_service.status(db):
        if d["available"]:
            out.append(("nodus_disk_used_percent", {"name": d["code"]}, float(d["percent"])))
    out.append(("nodus_alerts_active", {}, float(len(alert_service.active_jobs(db)))))
    new = db.scalar(select(func.count()).select_from(VoicemailMessage).where(
        VoicemailMessage.listened_at.is_(None))) or 0  # fmt: skip
    out.append(("nodus_voicemail_new", {}, float(new)))
    t = qs.thresholds(db)
    recent = db.scalars(select(Cdr).where(
        Cdr.started_at >= clock.utcnow() - timedelta(hours=1),
        Cdr.qos_packets.is_not(None))).all()  # fmt: skip
    out.append(("nodus_quality_bad_calls_1h", {}, float(sum(1 for c in recent if qs.is_bad(c, t)))))
    for r in resource_service.report(db, 1):
        if r["rss_mb"] is None:
            continue
        lab = {"service": r["service"]}
        out.append(("nodus_process_rss_bytes", lab, r["rss_mb"] * 1024 * 1024))
        if r["fds"] is not None:
            out.append(("nodus_process_open_fds", lab, float(r["fds"])))
        if r["threads"] is not None:
            out.append(("nodus_process_threads", lab, float(r["threads"])))
    return out


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def prometheus(metrics: list[Metric]) -> str:
    lines: list[str] = []
    seen: set[str] = set()
    for name, labels, value in metrics:
        if name not in seen:
            seen.add(name)
            help_, typ = HELP.get(name, (name, "gauge"))
            lines += [f"# HELP {name} {help_}", f"# TYPE {name} {typ}"]
        lab = ",".join(f'{k}="{_esc(v)}"' for k, v in labels.items())
        lines.append(f"{name}{{{lab}}} {value:g}" if lab else f"{name} {value:g}")
    return "\n".join(lines) + "\n"


def flat(metrics: list[Metric]) -> dict[str, float]:
    """Для Zabbix: плоский словарь «имя[метка=значение]» → число (ключи удобны для JSONPath)."""
    out: dict[str, float] = {}
    for name, labels, value in metrics:
        key = name + "".join(f"_{v}" for v in labels.values())
        out[key] = value
    return out
