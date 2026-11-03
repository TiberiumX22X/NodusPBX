"""Разбор журнала звонков (CSV Yeastar): что сделал бы антифрод, ничего не блокируя.

Ищет: номера, которых нет в плане нумерации, и волны автодозвона (много разных звонящих на
разные добавочные за короткое окно, почти без ответов). Пороги берёт у правил антифрода.
"""

from __future__ import annotations

import csv
import io
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime
from typing import Any

from nodus import numberplan

COLS = {
    "time": ("time", "время"),
    "caller": ("caller number", "номер звонящего", "номер абонента а"),
    "callee": ("callee number", "номер вызываемого", "номер абонента б"),
    "name": ("callee name", "имя вызываемого"),
    "status": ("status", "статус"),
    "talk": ("talk duration", "длительность разговора"),
    "kind": ("communication type", "тип связи"),
    "record": ("recordfile", "файл записи"),
}
ANSWERED = ("answered", "отвечен")
MAX_ROWS = 200_000


class ReviewError(ValueError):
    pass


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace")


def _parse_time(s: str) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(s.strip(), fmt)  # noqa: DTZ007
        except ValueError:
            continue
    return None


def review(
    data: bytes,
    registry: Any = None,
    *,
    window_seconds: int = 900,
    wave_calls: int = 8,
    wave_callees: int = 6,
    wave_noanswer: float = 0.8,
) -> dict[str, Any]:
    text = _decode(data)
    delim = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
    rd = csv.reader(io.StringIO(text), delimiter=delim)
    try:
        head = [h.strip().lower() for h in next(rd)]
    except StopIteration as e:
        raise ReviewError("Файл пустой") from e
    idx: dict[str, int] = {}
    for key, names in COLS.items():
        for i, h in enumerate(head):
            if h in names:
                idx[key] = i
                break
    for need in ("time", "caller", "callee", "status"):
        if need not in idx:
            raise ReviewError(
                "Не найден столбец «" + COLS[need][0] + "»: это не выгрузка журнала звонков Yeastar"
            )

    def cell(rec: list[str], key: str) -> str:
        i = idx.get(key)
        return rec[i].strip() if i is not None and i < len(rec) else ""

    rows: list[dict[str, Any]] = []
    skipped = 0
    for rec in rd:
        if not rec or not "".join(rec).strip():
            continue
        t = _parse_time(cell(rec, "time"))
        if t is None:
            skipped += 1
            continue
        if len(rows) >= MAX_ROWS:
            raise ReviewError(f"Слишком много строк (больше {MAX_ROWS}): разбейте файл по дням")
        kind = cell(rec, "kind").lower()
        if kind and kind not in ("inbound", "входящий"):
            continue
        rows.append(
            {
                "t": t,
                "time": cell(rec, "time"),
                "caller": cell(rec, "caller"),
                "callee": cell(rec, "callee"),
                "name": cell(rec, "name"),
                "answered": cell(rec, "status").lower() in ANSWERED,
                "talk": cell(rec, "talk"),
                "record": cell(rec, "record"),
            }
        )
    rows.sort(key=lambda r: r["t"])
    times = [r["t"].timestamp() for r in rows]
    half = window_seconds / 2
    for i, r in enumerate(rows):
        lo = bisect_left(times, times[i] - half)
        hi = bisect_right(times, times[i] + half)
        w = rows[lo:hi]
        r["wave"] = (
            len(w) >= wave_calls
            and len({x["callee"] for x in w}) >= wave_callees
            and sum(not x["answered"] for x in w) / len(w) >= wave_noanswer
        )
        res = numberplan.classify(r["caller"], registry)
        r["kind"], r["valid"], r["reason"] = res.kind, res.valid, res.reason
        flags = []
        if not res.valid:
            flags.append("несуществующий номер: " + res.reason)
        if r["wave"]:
            flags.append("волна: много разных абонентов за минуты без ответа")
        if res.kind == "kz":
            flags.append("Казахстан (+7 7xx), норма")
        elif res.kind == "foreign":
            flags.append("другая страна, норма")
        r["flags"] = flags
        if not res.valid:
            r["verdict"] = "прослушать запись" if r["answered"] else "мошенник вероятно"
        elif r["wave"] and not r["answered"]:
            r["verdict"] = "подозрительно (волна)"
        else:
            r["verdict"] = "норма"
        del r["t"]
    counts = Counter(r["verdict"] for r in rows)
    callers = Counter(r["caller"] for r in rows if r["verdict"] != "норма")
    return {
        "total": len(rows),
        "skipped": skipped,
        "counts": dict(counts),
        "bad_numbers": len({r["caller"] for r in rows if not r["valid"]}),
        "waves": sum(1 for r in rows if r["wave"]),
        "top_callers": [{"caller": c, "calls": n} for c, n in callers.most_common(20)],
        "rows": [r for r in rows if r["verdict"] != "норма"][:5000],
    }
