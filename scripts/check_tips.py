"""Правило проекта: у каждого действия и поля интерфейса есть подсказка при наведении (title).

Проверяются кнопки, ссылки-переходы, поля ввода, списки и многострочные поля в шаблонах .vue.
Исключение — атрибут data-notip (скрытые и служебные элементы).
Запуск: python scripts/check_tips.py [файлы...]; без аргументов — вся web/src.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = re.compile(
    r"<(button|select|input|textarea|a)\b((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>", re.DOTALL
)
HAS_TIP = re.compile(r"(?<![\w:-])(:|v-bind:)?title\s*=")


def template_of(text: str) -> tuple[str, int]:
    m = re.search(r"<template>", text)
    if not m:
        return "", 0
    end = text.find("</template>\n\n<script")
    if end == -1:
        end = text.rfind("</template>")
    return text[m.end() : end], text[: m.end()].count("\n")


def problems(path: Path) -> list[str]:
    text = path.read_text()
    tpl, offset = template_of(text)
    out = []
    for m in TAG.finditer(tpl):
        name, attrs = m.group(1), m.group(2)
        if "data-notip" in attrs:
            continue
        if name == "input" and re.search(r"type\s*=\s*\"hidden\"", attrs):
            continue
        if name == "a" and "href" not in attrs and "@click" not in attrs:
            continue
        if HAS_TIP.search(attrs):
            continue
        line = offset + tpl[: m.start()].count("\n") + 1
        out.append(f"{path.relative_to(ROOT)}:{line}: <{name}> без подсказки (title)")
    return out


def main(argv: list[str]) -> int:
    files = [Path(a).resolve() for a in argv] or sorted(
        (ROOT / "web" / "src").rglob("*.vue")
    )
    bad: list[str] = []
    for f in files:
        bad += problems(f)
    for line in bad:
        print(line)
    if bad:
        print(
            f"Без подсказки: {len(bad)}. Добавьте title (или data-notip для служебных элементов)."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
