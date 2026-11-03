"""Внешний архив: копирование записей и резервных копий на хранилище (NAS и т. п.).

Выключен по умолчанию. Работает в службе AGI на главном узле. Способы:
  smb/nfs — хранилище подключается из портала (помощник root монтирует его в /mnt/nodus-archive и
          вносит в fstab); если оно отвалилось, перед проходом запрашивается подключение заново —
          так же после переключения узлов; пароль SMB лежит в базе зашифрованным;
  path  — папка, смонтированная администратором (NFS/SMB в /etc/fstab); корень архива должен уже
          существовать, иначе копии легли бы на локальный диск вместо хранилища;
  rsync — сервер rsync (модуль на NAS), пароль в NODUS_ARCHIVE_PASSWORD файла nodus.env.
Архив ничего не удаляет: сроки хранения на хранилище задаёт администратор. Файлы кладутся с тем же
относительным путём, что и на узле; копии — в подпапку backups/.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess  # noqa: S404
import time
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import clock, secrets_store
from nodus.models import Recording
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.archive")
BATCH = 200
STATUS_FILE = ".archive-status.json"
MOUNTED_MODES = ("smb", "nfs")
SECRET_KEY = "archive.password"  # noqa: S105
REMOUNT_PAUSE = 300  # не чаще, чем раз в 5 минут просим помощника подключить хранилище
_last_mount_request = 0.0


def mount_point() -> Path:
    return Path(os.environ.get("NODUS_ARCHIVE_MOUNT", "/mnt/nodus-archive"))


Runner = Callable[[list[str], str], int]


class ArchiveError(RuntimeError):
    pass


def configured(db: Session) -> dict[str, str] | None:
    """Настройки архива или None, если архив выключен."""
    if not get_setting(db, "archive.enabled"):
        return None
    return _cfg(db)


def _cfg(db: Session) -> dict[str, str]:
    cfg = {
        k: str(get_setting(db, f"archive.{k}"))
        for k in ("mode", "path", "host", "module", "user", "share")
    }
    if cfg["mode"] in MOUNTED_MODES:
        cfg["path"] = str(mount_point())
    return cfg


def check_config(cfg: dict[str, str]) -> None:
    if cfg["mode"] in MOUNTED_MODES:
        if not (cfg["host"] and cfg["share"]):
            raise ArchiveError("Для SMB/NFS нужны адрес сервера и папка (ресурс)")
        if cfg["mode"] == "smb" and not cfg["user"]:
            raise ArchiveError("Для SMB нужен пользователь")
    elif cfg["mode"] == "path":
        if not cfg["path"]:
            raise ArchiveError("Не задана папка архива")
    elif cfg["mode"] == "rsync":
        if not (cfg["host"] and cfg["module"] and cfg["user"]):
            raise ArchiveError("Для rsync нужны адрес, модуль и пользователь")
    else:
        raise ArchiveError("Неизвестный способ архива")


def real_runner(password: str) -> Runner:
    def run(args: list[str], files: str) -> int:
        env = {**os.environ, "RSYNC_PASSWORD": password}
        p = subprocess.run(["rsync", *args], input=files, text=True, capture_output=True,  # noqa: S603, S607
                           env=env, check=False, timeout=1800)  # fmt: skip
        if p.returncode != 0:
            log.warning("rsync (архив) код %s: %s", p.returncode, p.stderr.strip()[:300])
        return p.returncode

    return run


def is_mounted() -> bool:
    return os.path.ismount(mount_point())


def mount_request(db: Session) -> None:
    """Попросить помощника root подключить хранилище (параметры — в files/archive.json, 0600)."""
    from nodus import apply_service as ap

    cfg = _cfg(db)
    check_config(cfg)
    d = ap.files_dir()
    d.mkdir(mode=0o700, exist_ok=True)
    f = d / "archive.json"
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(
            {
                "type": cfg["mode"], "host": cfg["host"], "share": cfg["share"],
                "user": cfg["user"], "password": secrets_store.get(db, SECRET_KEY) or "",
            },
            fh,
        )  # fmt: skip
    try:
        ap.submit("archive-mount")
    except ap.ApplyError:
        f.unlink(missing_ok=True)
        raise


def ensure_mounted(db: Session) -> None:
    """Для SMB/NFS: если хранилище не подключено (перезагрузка, переключение узлов), запросить."""
    global _last_mount_request  # noqa: PLW0603
    if is_mounted():
        return
    if time.monotonic() - _last_mount_request > REMOUNT_PAUSE or _last_mount_request == 0.0:
        _last_mount_request = time.monotonic()
        try:
            mount_request(db)
        except Exception as e:  # noqa: BLE001
            raise ArchiveError(
                f"Хранилище не подключено, запрос на подключение не принят: {e}"
            ) from e
    raise ArchiveError(
        "Хранилище не подключено; запрошено подключение, повтор на следующем проходе"
    )


def _root(cfg: dict[str, str]) -> Path:
    if cfg["mode"] in MOUNTED_MODES and not is_mounted():
        raise ArchiveError("Хранилище не подключено")
    root = Path(cfg["path"])
    if not root.is_dir():
        raise ArchiveError(f"Папка архива недоступна: {root} (хранилище не смонтировано?)")
    return root


def _url(cfg: dict[str, str], sub: str = "") -> str:
    return f"rsync://{cfg['user']}@{cfg['host']}/{cfg['module']}/{sub}"


def _rel(base: Path, path: str) -> str | None:
    try:
        return str(Path(path).resolve().relative_to(base.resolve()))
    except ValueError:
        return None


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.part")
    try:
        shutil.copyfile(src, tmp)
        if tmp.stat().st_size != src.stat().st_size:
            raise ArchiveError(f"Размер не совпал после копирования: {dst.name}")
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def test_target(db: Session, run: Runner | None = None) -> str:
    """Проверить доступность хранилища. Возвращает пояснение; при неудаче — ArchiveError."""
    cfg = _cfg(db)
    check_config(cfg)
    if cfg["mode"] in MOUNTED_MODES or cfg["mode"] == "path":
        root = _root(cfg)
        probe = root / f".nodus-test-{os.getpid()}"
        try:
            probe.write_text("ok")
            probe.unlink()
        except OSError as e:
            raise ArchiveError(f"В папку архива нельзя записать: {e}") from e
        return f"Папка {root} доступна для записи"
    run = run or real_runner(_password())
    if run(["--timeout=15", "--list-only", _url(cfg)], "") != 0:
        raise ArchiveError("Сервер rsync не отвечает или не принял логин и пароль")
    return f"Сервер {cfg['host']}, модуль {cfg['module']} отвечает"


def _password() -> str:
    from nodus.ha import read_env

    try:
        return read_env().get("NODUS_ARCHIVE_PASSWORD", "")
    except OSError:
        return ""


def push_recordings(db: Session, cfg: dict[str, str], run: Runner | None = None) -> int:
    base = Path(str(get_setting(db, "recordings.dir")))
    rows = db.scalars(
        select(Recording).where(Recording.archive_status == "none", Recording.deleted_at.is_(None),
                                Recording.sync_status != "missing").order_by(Recording.id)
        .limit(BATCH * 5)
    ).all()  # fmt: skip
    ready = [(r, rel) for r in rows if (rel := _rel(base, r.path)) and Path(r.path).is_file()]
    done = 0
    if cfg["mode"] != "rsync":
        root = _root(cfg)
        for r, rel in ready:
            _copy_file(Path(r.path), root / rel)
            r.archive_status = "archived"
            done += 1
            if done % 50 == 0:
                db.commit()
    else:
        run = run or real_runner(_password())
        for i in range(0, len(ready), BATCH):
            chunk = ready[i : i + BATCH]
            code = run(["-t", "--timeout=120", "--files-from=-", f"{base}/", _url(cfg)],
                       "\n".join(rel for _, rel in chunk) + "\n")  # fmt: skip
            if code != 0:
                raise ArchiveError(f"rsync вернул код {code}")
            for r, _ in chunk:
                r.archive_status = "archived"
            db.commit()
            done += len(chunk)
    db.commit()
    return done


def push_backups(db: Session, cfg: dict[str, str], run: Runner | None = None) -> None:
    d = Path(str(get_setting(db, "backup.dir")))
    files = sorted(d.glob("nodus-*.tar.gz")) if d.is_dir() else []
    if not files:
        return
    if cfg["mode"] != "rsync":
        dst = _root(cfg) / "backups"
        for f in files:
            if not (dst / f.name).exists():
                _copy_file(f, dst / f.name)
        return
    run = run or real_runner(_password())
    code = run(["-t", "--ignore-existing", "--timeout=300", "--include=nodus-*.tar.gz",
                "--exclude=*", f"{d}/", _url(cfg, "backups/")], "")  # fmt: skip
    if code != 0:
        raise ArchiveError(f"копии не отправлены: rsync вернул код {code}")


def pending(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Recording)
                     .where(Recording.archive_status == "none", Recording.deleted_at.is_(None),
                            Recording.sync_status != "missing")) or 0  # fmt: skip


def archived(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Recording)
                     .where(Recording.archive_status == "archived")) or 0  # fmt: skip


def write_status(db: Session, **fields: object) -> None:
    try:
        f = Path(str(get_setting(db, "recordings.dir"))) / STATUS_FILE
        f.write_text(json.dumps({"at": int(clock.utcnow().timestamp()), **fields}))
    except OSError:
        pass


def read_status(db: Session) -> dict | None:
    try:
        return json.loads((Path(str(get_setting(db, "recordings.dir"))) / STATUS_FILE).read_text())
    except (OSError, ValueError):
        return None


def cycle(db: Session, run: Runner | None = None) -> dict | None:
    """Один проход. None — архив выключен."""
    cfg = configured(db)
    if cfg is None:
        return None
    try:
        check_config(cfg)
        if cfg["mode"] in MOUNTED_MODES:
            ensure_mounted(db)
        n = push_recordings(db, cfg, run)
        push_backups(db, cfg, run)
        out: dict = {"ok": True, "sent": n, "pending": pending(db)}
    except Exception as e:  # noqa: BLE001
        db.rollback()
        out = {"ok": False, "error": str(e)[:200]}
    write_status(db, **out)
    return out
