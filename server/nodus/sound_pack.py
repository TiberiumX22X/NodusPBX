"""Языковой пакет звуков Asterisk (голосовые подсказки на русском).

Пакет в проект не входит: администратор скачивает официальный архив
(asterisk-core-sounds-ru-wav, лицензия CC BY-SA 3.0) и загружает его в портале. Файлы
распаковываются в `<ivr.sounds_dir>/lang/ru`; Asterisk находит их по ссылке
`/var/lib/asterisk/sounds/ru`, которую создаёт `deploy/asterisk-setup.sh` при установке и
обновлении. Язык вызова включается переменной канала NODUS_LANG (см. extensions.conf.tpl).
"""

from __future__ import annotations

import os
import re
import shutil
import tarfile
import tempfile
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from nodus.settings_store import get_setting

LANG = "ru"  # поддерживается один пакет: русский
LINK = "/var/lib/asterisk/sounds/ru"
MAX_ARCHIVE_BYTES = 300 * 1024 * 1024
MAX_UNPACKED_BYTES = 800 * 1024 * 1024
MAX_FILES = 30000
AUDIO_EXT = (".wav", ".ulaw", ".alaw", ".gsm", ".sln", ".sln16", ".g722", ".g729")
KEEP_EXT = AUDIO_EXT + (".txt", ".md")


class PackError(ValueError):
    pass


def lang_root(db: Session) -> Path:
    return Path(str(get_setting(db, "ivr.sounds_dir"))) / "lang"


def pack_dir(db: Session) -> Path:
    return lang_root(db) / LANG


def language(db: Session) -> str:
    return str(get_setting(db, "sounds.language") or "")


def linked(db: Session) -> bool:
    """Ссылка для Asterisk есть и ведёт в папку пакета."""
    try:
        return os.path.islink(LINK) and Path(LINK).resolve() == pack_dir(db).resolve()
    except OSError:
        return False


def has_files(db: Session) -> bool:
    """Быстрая проверка (на каждый звонок): в папке пакета что-то лежит."""
    d = pack_dir(db)
    return d.is_dir() and any(d.iterdir())


def status(db: Session) -> dict[str, Any]:
    d = pack_dir(db)
    files = size = 0
    if d.is_dir():
        for p in d.rglob("*"):
            if p.is_file():
                size += p.stat().st_size
                if p.suffix.lower() in AUDIO_EXT:
                    files += 1
    return {"lang": LANG, "installed": files > 0, "files": files, "size_bytes": size,
            "linked": linked(db), "active": language(db) == LANG,
            "license": (d / "LICENSE.txt").is_file() or (d / "LICENSE").is_file()}  # fmt: skip


def _safe(member: tarfile.TarInfo) -> bool:
    name = member.name
    parts = Path(name).parts
    if name.startswith("/") or ".." in parts:
        return False
    return member.isdir() or member.isreg()


def install(db: Session, archive: str) -> dict[str, Any]:
    """Распаковывает tar.gz по пути `archive` в папку пакета, заменяя прежний."""
    root = lang_root(db)
    root.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".unpack-", dir=root))
    try:
        total = count = audio = 0
        try:
            with tarfile.open(archive, "r:*") as tf:
                for m in tf:
                    if not _safe(m):
                        if m.issym() or m.islnk() or m.isdev():
                            continue  # ссылки и устройства пропускаем
                        raise PackError("В архиве недопустимые пути")
                    if m.isreg():
                        total += m.size
                        count += 1
                        if total > MAX_UNPACKED_BYTES or count > MAX_FILES:
                            raise PackError("Архив слишком велик после распаковки")
                        if not m.name.lower().endswith(KEEP_EXT) and not Path(
                            m.name
                        ).name.upper().startswith(("LICENSE", "CREDITS", "CHANGES")):
                            continue
                        if m.name.lower().endswith(AUDIO_EXT):
                            audio += 1
                    tf.extract(m, tmp, filter="data")
        except (tarfile.TarError, EOFError, OSError) as e:
            raise PackError("Файл не похож на архив tar.gz со звуками") from e
        if audio == 0:
            raise PackError("В архиве нет звуковых файлов (wav, ulaw, gsm, sln)")
        for p in [tmp, *tmp.rglob("*")]:
            p.chmod(0o755 if p.is_dir() else 0o644)
        target = pack_dir(db)
        old = None
        if target.exists():
            old = root / f".old-{os.getpid()}"
            target.rename(old)
        tmp.rename(target)
        if old is not None:
            shutil.rmtree(old, ignore_errors=True)
        return status(db)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def remove(db: Session) -> None:
    shutil.rmtree(pack_dir(db), ignore_errors=True)


# ---- выбор звуков пакета (системные сообщения, проверка звука) ----------------------------------

NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,200}$")
# Явно подходящие звуки стандартного пакета для системных сообщений: берётся первый найденный.
SUGGEST: dict[str, list[str]] = {
    "invalid_number": ["pbx-invalid", "ss-noservice", "check-number-dial-again"],
    "busy": ["pbx-busy", "vm-isonphone", "all-circuits-busy-now"],
    "hold": ["pls-wait-connect-call", "pls-hold-while-try"],
    "error": ["cannot-complete-as-dialed", "call-cannot-be-completed", "ss-noservice"],
}


def names(db: Session) -> list[str]:
    """Имена звуков пакета (без расширения, относительно папки пакета), по алфавиту."""
    d = pack_dir(db)
    if not d.is_dir():
        return []
    out: set[str] = set()
    for p in d.rglob("*"):
        if p.is_file() and p.suffix.lower() in AUDIO_EXT:
            out.add(p.relative_to(d).with_suffix("").as_posix())
    return sorted(out)


def suggestions(db: Session) -> dict[str, str]:
    have = set(names(db))
    return {k: next((n for n in c if n in have), "") for k, c in SUGGEST.items() if k != "hold"}


def resolve(db: Session, name: str) -> tuple[str, Path | None]:
    """База пути (без расширения) и сам файл звука пакета; ("", None), если звука нет."""
    if not name or not NAME_RE.match(name) or ".." in name.split("/"):
        return "", None
    base = pack_dir(db) / name
    for ext in AUDIO_EXT:
        f = Path(str(base) + ext)
        if f.is_file():
            root = pack_dir(db).resolve()
            if root in f.resolve().parents:
                return str(base), f
    return "", None


def wav_names(db: Session) -> list[str]:
    """Звуки пакета, которые можно поставить в музыку на удержании (только wav)."""
    return [n for n in names(db) if (resolve(db, n)[1] or Path()).suffix.lower() == ".wav"]


def moh_suggestions(db: Session) -> list[str]:
    """Готовая музыка из пакета (папка moh, имена с music), иначе подходящая фраза ожидания."""
    wav = wav_names(db)
    music = [n for n in wav if n.startswith("moh/") or "music" in n.lower()]
    if music:
        return music[:20]
    first = next((n for n in SUGGEST["hold"] if n in wav), "")
    return [first] if first else []
