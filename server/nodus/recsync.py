"""Копирование записей разговоров между двумя узлами (rsync по протоколу rsyncd, порт 8730).

Работает в службе AGI, а она запущена только на главном узле. Запись попадает в строку recordings
уже закрытой (sync_status = 'local'); после копирования строка получает 'synced'. После
переключения новый главный докачивает с соседа записи, которые тот не успел отдать ('local', а файла
нет), и помечает безвозвратно потерянные 'missing'. Резервный узел чистит файлы, которые главный
уже удалил по сроку хранения (sweep).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess  # noqa: S404
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import Recording
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.recsync")
PORT = 8730
BATCH = 200
STATUS_FILE = ".sync-status.json"

# (аргументы rsync, список файлов на стандартный ввод) -> код возврата
Runner = Callable[[list[str], str], int]


def real_runner(password: str) -> Runner:
    def run(args: list[str], files: str) -> int:
        env = {**os.environ, "RSYNC_PASSWORD": password}
        p = subprocess.run(["rsync", *args], input=files, text=True, capture_output=True,  # noqa: S603, S607
                           env=env, check=False, timeout=900)  # fmt: skip
        if p.returncode != 0:
            log.warning("rsync код %s: %s", p.returncode, p.stderr.strip()[:300])
        return p.returncode

    return run


def _rel(base: Path, path: str) -> str | None:
    """Путь относительно папки записей; None, если файл вне её (чужие пути не копируем)."""
    try:
        return str(Path(path).resolve().relative_to(base.resolve()))
    except ValueError:
        return None


def _url(peer: str, port: int) -> str:
    return f"rsync://nodus@{peer}:{port}/recordings/"


def push(db: Session, peer: str, run: Runner, port: int = PORT) -> int:
    """Отдать соседу готовые записи. Возвращает число скопированных; при ошибке — исключение."""
    base = Path(str(get_setting(db, "recordings.dir")))
    rows = db.scalars(
        select(Recording).where(Recording.sync_status == "local", Recording.deleted_at.is_(None))
        .order_by(Recording.id).limit(BATCH * 5)
    ).all()  # fmt: skip
    ready = [(r, rel) for r in rows if (rel := _rel(base, r.path)) and Path(r.path).is_file()]
    done = 0
    for i in range(0, len(ready), BATCH):
        chunk = ready[i : i + BATCH]
        code = run(["-t", "--timeout=60", "--files-from=-", f"{base}/", _url(peer, port)],
                   "\n".join(rel for _, rel in chunk) + "\n")  # fmt: skip
        if code != 0:
            raise RuntimeError(f"rsync вернул код {code}")
        for r, _ in chunk:
            r.sync_status = "synced"
        db.commit()
        done += len(chunk)
    return done


def pull_missing(db: Session, peer: str, run: Runner, port: int = PORT) -> tuple[int, int]:
    """Докачать с соседа записи, которых нет здесь. Возвращает (получено, потеряно)."""
    base = Path(str(get_setting(db, "recordings.dir")))
    rows = db.scalars(
        select(Recording).where(Recording.sync_status == "local", Recording.deleted_at.is_(None))
        .order_by(Recording.id).limit(BATCH * 5)
    ).all()  # fmt: skip
    absent = [(r, rel) for r in rows if (rel := _rel(base, r.path)) and not Path(r.path).is_file()]
    got = lost = 0
    for i in range(0, len(absent), BATCH):
        chunk = absent[i : i + BATCH]
        run(["-t", "--timeout=60", "--files-from=-", _url(peer, port), f"{base}/"],
            "\n".join(rel for _, rel in chunk) + "\n")  # fmt: skip
        for r, _ in chunk:
            if Path(r.path).is_file():
                got += 1
                r.sync_status = "synced"
            elif r.created_at < clock.utcnow() - timedelta(days=1):
                r.sync_status = "missing"  # нигде нет: не ждать вечно
                lost += 1
        db.commit()
    return got, lost


def sweep(db: Session, days: int = 30) -> int:
    """Удалить файлы записей, которые главный узел уже убрал по сроку хранения."""
    cutoff = clock.utcnow() - timedelta(days=days)
    n = 0
    for r in db.scalars(select(Recording).where(Recording.deleted_at.is_not(None),
                                                Recording.deleted_at > cutoff)):  # fmt: skip
        try:
            os.remove(r.path)
            n += 1
        except FileNotFoundError:
            pass
        except OSError:
            log.warning("не удалось удалить %s", r.path)
    return n


def write_status(db: Session, **fields: object) -> None:
    base = Path(str(get_setting(db, "recordings.dir")))
    f = base / STATUS_FILE
    try:
        f.write_text(json.dumps({"at": int(clock.utcnow().timestamp()), **fields}))
    except OSError:
        pass  # папки нет или нет прав: состояние не обязательно


def read_status(db: Session) -> dict | None:
    try:
        return json.loads((Path(str(get_setting(db, "recordings.dir"))) / STATUS_FILE).read_text())
    except (OSError, ValueError):
        return None


def push_backups(db: Session, peer: str, run: Runner, port: int = PORT) -> None:
    """Копии (мелкие, неизменяемые файлы) отдать соседу целиком; существующие не перезаписывать."""
    d = Path(str(get_setting(db, "backup.dir")))
    if not d.is_dir() or not any(d.glob("nodus-*.tar.gz")):
        return
    code = run(["-t", "--ignore-existing", "--timeout=120", "--include=nodus-*.tar.gz", "--exclude=*",
                f"{d}/", f"rsync://nodus@{peer}:{port}/backups/"], "")  # fmt: skip
    if code != 0:
        raise RuntimeError(f"копии не отданы: rsync вернул код {code}")


def cycle(db: Session, peer: str, run: Runner, port: int = PORT) -> dict:
    """Один проход: докачать недостающее, затем отдать новое."""
    try:
        got, lost = pull_missing(db, peer, run, port)
        pushed = push(db, peer, run, port)
        push_backups(db, peer, run, port)
        pending = db.scalar(select(func.count()).select_from(Recording)
                            .where(Recording.sync_status == "local",
                                   Recording.deleted_at.is_(None))) or 0  # fmt: skip
        out = {"ok": True, "pushed": pushed, "pulled": got, "lost": lost, "pending": pending}
    except Exception as e:  # noqa: BLE001
        db.rollback()
        out = {"ok": False, "error": str(e)[:200]}
    write_status(db, **out)
    return out
