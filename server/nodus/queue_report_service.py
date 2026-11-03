"""Отчёты по очередям: ожидание, потери, уровень сервиса (SLA), нагрузка по часам, операторы.

Источник — журнал очередей Asterisk (таблица queue_log, её пишет сам Asterisk). События:
ENTERQUEUE (встал в очередь), CONNECT (соединён, data1 — ожидание), COMPLETECALLER/COMPLETEAGENT
(разговор закончен, data2 — длительность), ABANDON (сам положил трубку, data3 — ожидание),
EXITWITHTIMEOUT и EXITEMPTY (ушёл по таймауту / из пустой очереди), RINGNOANSWER (оператор не
ответил).
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from nodus import clock
from nodus import voicemail_service as vs
from nodus.asterisk_sync import queue_name
from nodus.models import CallQueue, Extension, QueueLog, Setting
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

log = logging.getLogger("nodus.queue_report")
EVENTS = ("ENTERQUEUE", "CONNECT", "COMPLETECALLER", "COMPLETEAGENT", "ABANDON",
          "EXITWITHTIMEOUT", "EXITEMPTY", "RINGNOANSWER")  # fmt: skip
MAX_ROWS = 300_000


def _int(v: str | None) -> int:
    try:
        return int(float(v or 0))
    except ValueError:
        return 0


def _bounds(db: Session, d_from: date, d_to: date) -> tuple[datetime, datetime]:
    tz = station_tz(db)
    return (datetime.combine(d_from, time.min, tz),
            datetime.combine(d_to + timedelta(days=1), time.min, tz))  # fmt: skip


def _pct(a: int, b: int) -> float:
    return round(100 * a / b, 1) if b else 0.0


def _blank() -> dict[str, Any]:
    return {"entered": 0, "answered": 0, "abandoned": 0, "timeout": 0, "empty": 0,
            "waits": [], "abandon_waits": [], "talks": [], "sla_ok": 0}  # fmt: skip


def _finish(acc: dict[str, Any]) -> dict[str, Any]:
    lost = acc["abandoned"] + acc["timeout"] + acc["empty"]
    waits, aw, talks = acc.pop("waits"), acc.pop("abandon_waits"), acc.pop("talks")
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else 0.0  # noqa: E731
    return {
        **acc, "lost": lost, "answered_pct": _pct(acc["answered"], acc["entered"]),
        "lost_pct": _pct(lost, acc["entered"]), "sla_pct": _pct(acc["sla_ok"], acc["entered"]),
        "avg_wait": avg(waits), "max_wait": max(waits, default=0),
        "avg_abandon_wait": avg(aw), "avg_talk": avg(talks), "total_talk": sum(talks),
    }  # fmt: skip


def report(db: Session, d_from: date, d_to: date, queue_id: int | None = None) -> dict[str, Any]:
    start, end = _bounds(db, d_from, d_to)
    tz = station_tz(db)
    sla = int(get_setting(db, "queues.sla_seconds"))
    names = {queue_name(q.id): q for q in db.scalars(select(CallQueue))}
    exts = {e.number: e.name for e in db.scalars(select(Extension))}
    q = (select(QueueLog.ts, QueueLog.queuename, QueueLog.agent, QueueLog.event,
                QueueLog.data1, QueueLog.data2, QueueLog.data3)
         .where(QueueLog.ts >= start, QueueLog.ts < end, QueueLog.event.in_(EVENTS))
         .order_by(QueueLog.id).limit(MAX_ROWS))  # fmt: skip
    if queue_id is not None:
        q = q.where(QueueLog.queuename == queue_name(queue_id))
    per: dict[str, dict[str, Any]] = {}
    total = _blank()
    hours = [{"hour": h, "entered": 0, "lost": 0} for h in range(24)]
    agents: dict[str, dict[str, Any]] = {}
    for ts, qn, agent, ev, d1, d2, d3 in db.execute(q):
        if qn not in names:
            continue
        acc = per.setdefault(qn, _blank())
        hour = ts.astimezone(tz).hour
        for a in (acc, total):
            if ev == "ENTERQUEUE":
                a["entered"] += 1
            elif ev == "CONNECT":
                a["answered"] += 1
                a["waits"].append(_int(d1))
                if _int(d1) <= sla:
                    a["sla_ok"] += 1
            elif ev in ("COMPLETECALLER", "COMPLETEAGENT"):
                a["talks"].append(_int(d2))
            elif ev == "ABANDON":
                a["abandoned"] += 1
                a["abandon_waits"].append(_int(d3))
            elif ev == "EXITWITHTIMEOUT":
                a["timeout"] += 1
            elif ev == "EXITEMPTY":
                a["empty"] += 1
        if ev == "ENTERQUEUE":
            hours[hour]["entered"] += 1
        elif ev in ("ABANDON", "EXITWITHTIMEOUT", "EXITEMPTY"):
            hours[hour]["lost"] += 1
        if ev in ("CONNECT", "COMPLETECALLER", "COMPLETEAGENT", "RINGNOANSWER") and agent:
            num = agent.split("/", 1)[-1]
            blank = {"number": num, "name": exts.get(num, ""), "answered": 0,
                     "talk_seconds": 0, "missed": 0}  # fmt: skip
            ag = agents.setdefault(num, blank)
            if ev == "CONNECT":
                ag["answered"] += 1
            elif ev == "RINGNOANSWER":
                ag["missed"] += 1
            else:
                ag["talk_seconds"] += _int(d2)
    queues = []
    for qn, acc in sorted(per.items(), key=lambda kv: names[kv[0]].number):
        cq = names[qn]
        queues.append({"id": cq.id, "number": cq.number, "name": cq.name, **_finish(acc)})
    for ag in agents.values():
        ag["avg_talk"] = round(ag["talk_seconds"] / ag["answered"], 1) if ag["answered"] else 0.0
    return {
        "date_from": d_from.isoformat(), "date_to": d_to.isoformat(), "sla_seconds": sla,
        "total": _finish(total), "queues": queues, "hours": hours,
        "agents": sorted(agents.values(), key=lambda a: -a["answered"]),
    }  # fmt: skip


CSV_COLUMNS = [
    ("number", "Номер"), ("name", "Очередь"), ("entered", "Поступило"), ("answered", "Принято"),
    ("lost", "Потеряно"), ("abandoned", "Положили трубку"), ("timeout", "Таймаут"),
    ("empty", "Нет операторов"), ("answered_pct", "Принято, %"), ("sla_pct", "SLA, %"),
    ("avg_wait", "Среднее ожидание, с"), ("max_wait", "Макс. ожидание, с"),
    ("avg_abandon_wait", "Ожидание до потери, с"), ("avg_talk", "Средний разговор, с"),
]  # fmt: skip


def csv_rows(rep: dict[str, Any]) -> tuple[list[dict[str, str]], list[list[Any]]]:
    cols = [{"title": t} for _, t in CSV_COLUMNS]
    rows = [[q[k] for k, _ in CSV_COLUMNS] for q in rep["queues"]]
    return cols, rows


# ---- письмо раз в неделю ---------------------------------------------------------------------


def _text(rep: dict[str, Any], station: str) -> str:
    lines = [f"Отчёт по очередям {station}: {rep['date_from']} — {rep['date_to']}",
             f"Уровень сервиса: ответить за {rep['sla_seconds']} с", ""]  # fmt: skip
    t = rep["total"]
    lines.append(f"Всего: поступило {t['entered']}, принято {t['answered']} "
                 f"({t['answered_pct']}%), потеряно {t['lost']} ({t['lost_pct']}%), "
                 f"SLA {t['sla_pct']}%")  # fmt: skip
    for q in rep["queues"]:
        lines += ["", f"{q['number']} {q['name']}",
                  f"  поступило {q['entered']}, принято {q['answered']}, потеряно {q['lost']}",
                  f"  SLA {q['sla_pct']}%, среднее ожидание {q['avg_wait']} с, "
                  f"максимум {q['max_wait']} с, средний разговор {q['avg_talk']} с"]  # fmt: skip
    if not rep["queues"]:
        lines.append("За неделю звонков в очередях не было.")
    return "\n".join(lines)


def _set(db: Session, key: str, value: Any) -> None:
    db.execute(update(Setting).where(Setting.key == key).values(value=value))


def send_weekly(db: Session, sender: vs.MailSender | None = None) -> bool:
    """По понедельникам с 8 часов отправить итоги прошлой недели; одну неделю — один раз."""
    to = [x.strip() for x in str(get_setting(db, "queues.report_email")).split(",") if x.strip()]
    if not to:
        return False
    now = clock.utcnow().astimezone(station_tz(db))
    if now.weekday() != 0 or now.hour < 8:
        return False
    monday = now.date() - timedelta(days=7)
    label = monday.isoformat()
    if get_setting(db, "queues.report_last") == label:
        return False
    ch = vs.smtp_channel(db)
    if ch is None:
        return False
    rep = report(db, monday, monday + timedelta(days=6))
    from email.message import EmailMessage

    station = str(get_setting(db, "station.name"))
    msg = EmailMessage()
    msg["Subject"] = f"[{station}] Отчёт по очередям за неделю с {label}"[:200]
    msg["From"], msg["To"] = ch.config["from"], ", ".join(to)
    msg.set_content(_text(rep, station))
    (sender or vs._send_smtp)(ch, msg)
    _set(db, "queues.report_last", label)
    db.commit()
    return True
