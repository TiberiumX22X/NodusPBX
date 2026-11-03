"""Резервные копии: дамп базы, ключи и настройки узла одним архивом на самом узле.

В архиве лежит nodus.env с ключом шифрования: без него не расшифровать пароли SIP и секреты второго
фактора. Поэтому папка копий закрыта (0700), файлы 0600, а выносить архив можно только в надёжное
место. Копии с главного узла по rsync попадают и на резервный (recsync).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess  # noqa: S404
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from nodus import __version__, clock, station
from nodus.settings_store import get_setting
from nodus.stationtime import station_tz

log = logging.getLogger("nodus.backup")
NAME_RE = re.compile(r"nodus-\d{8}-\d{6}-(auto|manual)\.tar\.gz")
EXTRA_FILES = ("ha.conf",)  # лежат рядом с nodus.env


class BackupError(RuntimeError):
    pass


def env_file() -> Path:
    return Path(os.environ.get("NODUS_ENV_FILE", "/etc/nodus/nodus.env"))


def backup_dir(db: Session) -> Path:
    return Path(str(get_setting(db, "backup.dir")))


def _ensure_dir(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    d.chmod(0o700)


def _pg_url() -> str:
    url = os.environ.get("NODUS_MIGRATE_URL") or os.environ.get("NODUS_DATABASE_URL") or ""
    if not url:
        raise BackupError("не задан адрес базы (NODUS_MIGRATE_URL)")
    return url.replace("+psycopg", "", 1)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _migration_head() -> str | None:
    """Номер миграции. Читается ролью владельца: у роли портала доступа к alembic_version нет."""
    import psycopg

    try:
        with psycopg.connect(_pg_url(), connect_timeout=10) as conn:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
            return row[0] if row else None
    except psycopg.Error as e:
        raise BackupError(f"не удалось прочитать версию миграций: {e}") from e


def create(db: Session, kind: str = "manual") -> Path:
    """Сделать копию. Возвращает путь к архиву; при ошибке — BackupError (мусор удаляется)."""
    if kind not in ("auto", "manual"):
        raise BackupError("тип копии: auto или manual")
    d = backup_dir(db)
    _ensure_dir(d)
    now = clock.utcnow()
    name = f"nodus-{now:%Y%m%d-%H%M%S}-{kind}.tar.gz"
    final = d / name
    head = _migration_head()
    with tempfile.TemporaryDirectory(dir=d, prefix=".tmp-") as tmp:
        t = Path(tmp)
        dump = t / "db.dump"
        p = subprocess.run(["pg_dump", "-Fc", "-f", str(dump), _pg_url()],  # noqa: S603, S607
                           capture_output=True, text=True, check=False)  # fmt: skip
        if p.returncode != 0:
            raise BackupError(f"pg_dump: {p.stderr.strip()[:300]}")
        chk = subprocess.run(["pg_restore", "--list", str(dump)], capture_output=True,  # noqa: S603, S607
                             check=False)  # fmt: skip
        if chk.returncode != 0:
            raise BackupError("дамп базы не читается (pg_restore --list)")
        files = {"db.dump": dump}
        for fname, src in (
            ("nodus.env", env_file()),
            *((n, env_file().parent / n) for n in EXTRA_FILES),
        ):
            if src.is_file():
                shutil.copy2(src, t / fname)
                files[fname] = t / fname
        manifest = {"version": __version__, "created_at": now.isoformat(), "kind": kind,
                    "migration": head, "files": {n: _sha(f) for n, f in files.items()},
                    "station": station.describe(db)}  # fmt: skip
        (t / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
        part = d / (name + ".part")
        with tarfile.open(part, "w:gz") as tar:
            tar.add(t / "manifest.json", "manifest.json")
            for n, f in files.items():
                tar.add(f, n)
        part.chmod(0o600)
        part.replace(final)
    log.info("Резервная копия %s", final)
    return final


def listing(db: Session) -> list[dict]:
    d = backup_dir(db)
    if not d.is_dir():
        return []
    out = []
    for f in sorted(d.iterdir(), reverse=True):
        if NAME_RE.fullmatch(f.name) and f.is_file():
            st = f.stat()
            out.append({"name": f.name, "size": st.st_size, "kind": f.name.split("-")[-1][:-7],
                        "created_at": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat()})  # fmt: skip
    return out


def path_of(db: Session, name: str) -> Path:
    if not NAME_RE.fullmatch(name):
        raise BackupError("неверное имя копии")
    p = backup_dir(db) / name
    if not p.is_file():
        raise BackupError("копия не найдена")
    return p


def verify(path: Path) -> dict:
    """Проверить архив: состав, контрольные суммы, читаемость дампа. Возвращает manifest."""
    try:
        with tarfile.open(path) as tar, tempfile.TemporaryDirectory() as tmp:
            names = tar.getnames()
            if "manifest.json" not in names or "db.dump" not in names:
                raise BackupError("в архиве нет manifest.json или db.dump")
            for m in tar.getmembers():  # только простые файлы верхнего уровня
                if not m.isfile() or "/" in m.name or m.name.startswith("."):
                    raise BackupError(f"недопустимый элемент архива: {m.name}")
            tar.extractall(tmp, filter="data")  # noqa: S202
            manifest = json.loads((Path(tmp) / "manifest.json").read_text())
            for n, digest in manifest["files"].items():
                if _sha(Path(tmp) / n) != digest:
                    raise BackupError(f"контрольная сумма {n} не совпала")
            ok = subprocess.run(["pg_restore", "--list", str(Path(tmp) / "db.dump")],  # noqa: S603, S607
                                capture_output=True, check=False)  # fmt: skip
            if ok.returncode != 0:
                raise BackupError("дамп базы не читается")
            return manifest
    except (tarfile.TarError, OSError, KeyError, ValueError) as e:
        raise BackupError(f"архив повреждён: {e}") from e


def prune(db: Session) -> int:
    """Удалить автоматические копии старше backup.keep_days (последнюю оставить всегда)."""
    keep = int(get_setting(db, "backup.keep_days"))
    d = backup_dir(db)
    if not d.is_dir():
        return 0
    autos = sorted((f for f in d.iterdir() if NAME_RE.fullmatch(f.name) and f.name.endswith("-auto.tar.gz")),
                   reverse=True)  # fmt: skip
    cutoff = clock.utcnow().timestamp() - keep * 86400
    n = 0
    for f in autos[1:]:
        if f.stat().st_mtime < cutoff:
            f.unlink()
            n += 1
    return n


def due(db: Session) -> bool:
    """Пора ли делать копию: включено, день по расписанию, наступил час и сегодня ещё не делали."""
    if not get_setting(db, "backup.enabled"):
        return False
    tz = station_tz(db)
    now = clock.utcnow().astimezone(tz)
    if now.hour < int(get_setting(db, "backup.hour")):
        return False
    schedule = str(get_setting(db, "backup.schedule"))
    names = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
    today = names[now.weekday()]
    if schedule == "weekly" and today != get_setting(db, "backup.weekday"):
        return False
    if schedule == "days" and today not in get_setting(db, "backup.days"):
        return False
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for item in listing(db):
        if item["kind"] == "auto" and datetime.fromisoformat(item["created_at"]) >= start:
            return False
    return True


def stream(path: Path):
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            yield chunk
