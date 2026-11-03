"""План нумерации: приведение номера к международному виду и проверка кода.

Российский номер — +7 и 10 цифр. Первые три: код зоны ABC (3xx, 4xx, 8xx)
или код оператора DEF (9xx).
На 0, 1, 2, 5, 6 российских номеров нет; 7xx — Казахстан (тот же +7). Остальные страны — по коду
страны (ITU). Встроенный список кодов России составлен вручную и может отставать от реестра
Россвязи: администратор загружает реестр файлами (ABC-3xx, ABC-4xx, ABC-8xx, DEF-9xx), и тогда
проверка идёт по выданным диапазонам.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from typing import Any

# Коды зон России (ABC) по реестру Россвязи (октябрь 2026), плюс 840 и 940 — Абхазия (тоже +7)
RU_ABC = frozenset(
    (
        "301 302 336 341 342 343 345 346 347 349 351 352 353 365 381 382 383 384 385 388 "
        "390 391 394 395 401 411 413 415 416 421 423 424 426 427 471 472 473 474 475 481 "
        "482 483 484 485 486 487 491 492 493 494 495 496 498 499 800 801 802 803 804 805 "
        "806 807 808 809 810 811 812 813 814 815 816 817 818 820 821 831 833 834 835 836 "
        "841 842 843 844 845 846 847 848 851 855 856 857 860 861 862 863 865 866 867 869 "
        "871 872 873 877 878 879 840 940"
    ).split()
)

# Коды стран (ITU), кроме +7 и +1 с районами: достаточно для «такой код вообще есть»
_CC = (
    "1 20 211 212 213 216 218 220 221 222 223 224 225 226 227 228 229 230 231 232 233 234 235 "
    "236 237 238 239 240 241 242 243 244 245 246 247 248 249 250 251 252 253 254 255 256 257 "
    "258 260 261 262 263 264 265 266 267 268 269 27 290 291 297 298 299 30 31 32 33 34 350 "
    "351 352 353 354 355 356 357 358 359 36 370 371 372 373 374 375 376 377 378 380 381 382 "
    "383 385 386 387 389 39 40 41 420 421 423 43 44 45 46 47 48 49 500 501 502 503 504 505 "
    "506 507 508 509 51 52 53 54 55 56 57 58 590 591 592 593 594 595 596 597 598 599 60 61 62 "
    "63 64 65 66 670 672 673 674 675 676 677 678 679 680 681 682 683 685 686 687 688 689 690 "
    "691 692 7 800 808 81 82 84 850 852 853 855 856 86 870 878 880 881 882 883 886 888 90 91 "
    "92 93 94 95 960 961 962 963 964 965 966 967 968 970 971 972 973 974 975 976 977 979 98 "
    "992 993 994 995 996 998"
).split()
COUNTRY_CODES = frozenset(_CC)

ANON = {"", "ANONYMOUS", "RESTRICTED", "UNKNOWN", "UNAVAILABLE", "PRIVATE", "WITHHELD"}


@dataclass
class Result:
    e164: str  # +7XXXXXXXXXX или +код…; пусто, если разобрать нельзя
    kind: str  # ru_geo | ru_mobile | kz | foreign | hidden | internal | bad
    valid: bool
    reason: str
    country: str = ""  # RU, KZ, код страны


def canonical(raw: str) -> str:
    """Номер к виду +код…: 10 цифр, 8/7+10 — Россия; 810 и 00 — международный."""
    v = re.sub(r"[\s\-().]", "", (raw or "").strip())
    if not v:
        return ""
    if v.startswith("+"):
        return "+" + re.sub(r"\D", "", v)
    d = re.sub(r"\D", "", v)
    if v.upper() != d or not d:
        return ""
    if d.startswith("810") and len(d) > 10:
        return "+" + d[3:]
    if d.startswith("00") and len(d) > 8:
        return "+" + d[2:]
    if len(d) == 11 and d[0] in "78":
        return "+7" + d[1:]
    if len(d) == 10:
        return "+7" + d
    return "+" + d if len(d) >= 8 else ""


def classify(raw: str, registry: Any = None) -> Result:
    """Проверка номера. registry (необязательно): has_code(code), in_ranges(code, tail) → bool."""
    v = re.sub(r"[\s\-().]", "", (raw or "").strip())
    if v.upper() in ANON:
        return Result("", "hidden", True, "номер скрыт")
    if re.fullmatch(r"\d{1,6}", v):
        return Result("", "internal", True, "короткий номер")
    e = canonical(raw)
    if not e:
        return Result("", "bad", False, "не номер телефона")
    digits = e[1:]
    if len(digits) > 15:
        return Result(e, "bad", False, "длиннее 15 цифр (E.164)", "")
    if digits.startswith("7"):
        nat = digits[1:]
        if len(nat) != 10:
            return Result(e, "bad", False, "в номере +7 должно быть 10 цифр после кода", "RU")
        abc = nat[:3]
        if nat[0] == "7":
            return Result(e, "kz", True, "Казахстан (+7 7xx)", "KZ")
        if nat[0] not in "3489":
            return Result(e, "bad", False, f"в России нет номеров на «{nat[0]}»: код {abc}", "RU")
        kind = "ru_mobile" if nat[0] == "9" else "ru_geo"
        if registry is not None and registry.has_code(abc):
            if registry.in_ranges(abc, int(nat[3:])):
                return Result(e, kind, True, "номер из выданного диапазона", "RU")
            return Result(
                e, "bad", False, f"код {abc} есть, но такого диапазона никому не выдано", "RU"
            )
        if nat[0] == "9":
            return Result(e, kind, True, "мобильный код (реестр не загружен)", "RU")
        if abc in RU_ABC:
            return Result(e, kind, True, "код зоны есть в плане нумерации", "RU")
        return Result(e, "bad", False, f"кода зоны {abc} нет в плане нумерации России", "RU")
    for ln in (3, 2, 1):
        if digits[:ln] in COUNTRY_CODES:
            return Result(e, "foreign", True, f"код страны +{digits[:ln]}", digits[:ln])
    return Result(e, "bad", False, f"кода страны +{digits[:3]} не существует", "")


# ---- реестр Россвязи ---------------------------------------------------------------------------


def parse_registry(data: bytes) -> tuple[list[tuple[str, int, int, str, str]], int]:
    """Файл ABC-3xx/4xx/8xx или DEF-9xx из открытых данных Россвязи (CSV с «;»).

    Возвращает (строки (код, от, до, оператор, регион), число пропущенных строк).
    """
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1251", errors="replace")
    rows: list[tuple[str, int, int, str, str]] = []
    bad = 0
    for i, rec in enumerate(csv.reader(io.StringIO(text), delimiter=";")):
        if len(rec) < 3:
            bad += i > 0
            continue
        code, lo, hi = rec[0].strip(), rec[1].strip(), rec[2].strip()
        if not (re.fullmatch(r"\d{3}", code) and lo.isdigit() and hi.isdigit()):
            bad += i > 0  # первая строка — заголовок
            continue
        a, b = int(lo), int(hi)
        if not 0 <= a <= b <= 9_999_999:
            bad += 1
            continue
        op = rec[4].strip()[:128] if len(rec) > 4 else ""
        region = rec[5].strip()[:128] if len(rec) > 5 else ""
        rows.append((code, a, b, op, region))
    return rows, bad
