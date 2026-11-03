"""Выгрузка в CSV без опасных формул: ячейка с началом = + - @ не выполняется в Excel."""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable
from typing import Any

DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
PLAIN = re.compile(r"^[+\-]?[\d\s().\-]+$")  # телефон, число, дата со знаком: формулой не станет


def cell(v: Any) -> Any:
    if isinstance(v, str) and v.startswith(DANGEROUS) and not PLAIN.match(v):
        return "'" + v
    return v


class SafeWriter:
    def __init__(self, buf: Any, delimiter: str = ",") -> None:
        self._w = csv.writer(buf, delimiter=delimiter)

    def writerow(self, row: Iterable[Any]) -> Any:
        return self._w.writerow([cell(v) for v in row])

    def writerows(self, rows: Iterable[Iterable[Any]]) -> None:
        for r in rows:
            self.writerow(r)


def writer(buf: Any, delimiter: str = ",") -> SafeWriter:
    return SafeWriter(buf, delimiter)
