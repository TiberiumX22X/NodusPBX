"""Проверка правила «у узлов нет интернета»: в коде не должно быть внешних CDN и шрифтов."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTS = {".py", ".js", ".ts", ".vue", ".html", ".css", ".json", ".sh"}
SKIP_DIRS = {".venv", "node_modules", "dist", "__pycache__", ".pytest_cache", ".ruff_cache"}
BAD = re.compile(
    r"https?://[^\s\"']*(googleapis|gstatic|cdnjs|jsdelivr|unpkg|cloudflare|bootstrapcdn|fontawesome)",
    re.IGNORECASE,
)


def main() -> int:
    problems = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix not in EXTS:
            continue
        if SKIP_DIRS & set(path.relative_to(ROOT).parts) or path == Path(__file__).resolve():
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if BAD.search(line):
                problems.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()[:100]}")
    for p in problems:
        print("ВНЕШНЯЯ ССЫЛКА:", p)
    if problems:
        return 1
    print("offline: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
