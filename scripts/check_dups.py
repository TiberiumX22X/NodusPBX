#!/usr/bin/env python3
"""Защита от повторов: общие вещи живут в одном месте, копии в новом коде не допускаются.

Проверяет: часовой пояс станции читается только через nodus.stationtime; форматирование дат в вебе —
только из web/src/format.ts; одна и та же настройка не показывается в двух формах.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
bad: list[str] = []

# 1. часовой пояс станции
for f in (ROOT / "server/nodus").rglob("*.py"):
    if f.name in ("stationtime.py", "admin.py", "wizard_service.py", "os_settings.py"):
        continue
    for n, line in enumerate(f.read_text().splitlines(), 1):
        if "ZoneInfo(" in line and "station.timezone" in line:
            bad.append(f"{f.relative_to(ROOT)}:{n}: пояс станции читайте через nodus.stationtime.station_tz")

# 2. форматирование даты в вебе
for f in (ROOT / "web/src").rglob("*.vue"):
    for n, line in enumerate(f.read_text().splitlines(), 1):
        if re.match(r"const when\s*=", line):
            bad.append(f"{f.relative_to(ROOT)}:{n}: дату выводите через web/src/format.ts (when / whenFull)")

# 3. одна настройка — одна форма
seen: dict[str, str] = {}
for f in [ROOT / "web/src/settingsFields.ts", *(ROOT / "web/src").rglob("*.vue")]:
    for key in re.findall(r'\bkey: "([a-z_]+\.[a-z_0-9.]+)"', f.read_text()):
        where = str(f.relative_to(ROOT))
        if key in seen and seen[key] != where:
            bad.append(f"настройка {key} показана и в {seen[key]}, и в {where}")
        seen.setdefault(key, where)

if bad:
    print("\n".join(bad))
    print(f"Повторы: {len(bad)}. Вынесите общее в одно место.")
    sys.exit(1)
print("Повторов нет")
