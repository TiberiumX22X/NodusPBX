"""Где лежит программа (deploy, web, migrations).

Из исходников это каталог выше пакета `server`; у установленной станции пакет лежит в venv,
а сама программа — в /opt/nodus/app (рабочая папка служб). Поэтому: NODUS_APP_DIR, затем
рабочая папка, затем расположение исходников.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_root() -> Path:
    env = os.environ.get("NODUS_APP_DIR")
    if env:
        return Path(env)
    cwd = Path.cwd()
    for c in (cwd, cwd.parent):  # служба стоит в app или в app/server
        if (c / "deploy").is_dir() or (c / "migrations" / "versions").is_dir():
            return c
    src = Path(__file__).resolve().parents[2]
    if (src / "deploy").is_dir():
        return src
    installed = Path(sys.prefix).parent / "app"  # /opt/nodus/venv → /opt/nodus/app
    return installed if (installed / "deploy").is_dir() else src
