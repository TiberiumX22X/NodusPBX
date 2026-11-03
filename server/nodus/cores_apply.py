"""Дампы падений Asterisk: включение сбора и разбор дампов (запускается от root).

Включение: ядро пишет аварийные дампы в /var/lib/nodus-cores/incoming (kernel.core_pattern), а
службе Asterisk разрешён размер дампа (LimitCORE). Папка incoming доступна на запись только группе
asterisk (списка файлов она не даёт), поэтому дампы других программ в неё не попадают. После падения
systemd-путь nodus-cores.path запускает `process`: файл проверяется (обычный, не ссылка, одна
ссылка), переносится в закрытую папку root, по нему снимается трассировка потоков (gdb, если
установлен), хранятся три последних дампа, старше 30 суток удаляются. Дамп содержит память процесса
(пароли, звук) и доступен только root; портал видит только текст трассировки и список файлов.
Содержимое incoming пишет Asterisk, то есть недоверенный процесс: root его только переносит и
разбирает под ограничениями службы (см. deploy/nodus-cores.service).

Проверка: python -m nodus.cores_apply on|off|process
"""

from __future__ import annotations

import contextlib
import grp
import os
import re
import shutil
import stat
import subprocess  # noqa: S404
import sys
import time
from pathlib import Path

from nodus import asterisk_versions as av

PATTERN_NAME = "core.%e.%p.%t"
CORE_LIMIT = 2 * 1024**3  # потолок размера дампа, байт: обрезанный полезен, забитый диск — нет
INCOMING = "incoming"
ASTERISK_CORE = re.compile(r"core\.asterisk\.\d{1,10}\.\d{1,12}")
KEEP = 3  # сколько последних дампов хранить
MAX_AGE_DAYS = 30
BT_MAX_BYTES = 400_000
GDB_TIMEOUT = 300
STABLE_WAIT = float(os.environ.get("NODUS_CORES_STABLE_WAIT", "3"))
STABLE_TRIES = 40
SUFFIX = ".bt.txt"


def core_dir() -> Path:
    return Path(os.environ.get("NODUS_CORES_DIR", "/var/lib/nodus-cores"))


def incoming_dir() -> Path:
    return core_dir() / INCOMING


def sysctl_file() -> Path:
    return Path(os.environ.get("NODUS_CORES_SYSCTL", "/etc/sysctl.d/90-nodus-cores.conf"))


def dropin_file() -> Path:
    return Path(
        os.environ.get(
            "NODUS_CORES_DROPIN", "/etc/systemd/system/asterisk.service.d/nodus-cores.conf"
        )
    )


def pattern_file() -> Path:
    return Path(os.environ.get("NODUS_CORES_PATTERN", "/proc/sys/kernel/core_pattern"))


def asterisk_bin() -> str:
    return os.environ.get("NODUS_CORES_ASTERISK") or av.active_binary()


class CoresError(Exception):
    pass


def run(args: list[str], check: bool = True, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(  # noqa: S603
        args,
        capture_output=True,
        text=True,
        timeout=timeout,  # noqa: S603
        check=False,
    )
    if check and r.returncode != 0:
        raise CoresError(f"{' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def enabled() -> bool:
    return sysctl_file().is_file()


def _share_with_portal(path: Path, mode: int) -> None:
    """Файл доступен root и группе портала (если она есть); остальным — нет."""
    path.chmod(mode)
    with contextlib.suppress(KeyError, OSError):
        os.chown(path, 0, grp.getgrnam("nodus").gr_gid)


def enable() -> str:
    d = core_dir()
    d.mkdir(parents=True, exist_ok=True)
    _share_with_portal(d, 0o750)
    inc = incoming_dir()
    inc.mkdir(exist_ok=True)
    inc.chmod(0o730)  # root — всё; группа asterisk — создавать файлы, но не видеть список
    with contextlib.suppress(KeyError, OSError):
        os.chown(inc, 0, grp.getgrnam("asterisk").gr_gid)
    old = d / ".old_pattern"
    if not old.exists():
        with contextlib.suppress(OSError):
            old.write_text(pattern_file().read_text().strip(), encoding="utf-8")
    want = f"{inc}/{PATTERN_NAME}"
    sysctl_file().parent.mkdir(parents=True, exist_ok=True)
    sysctl_file().write_text(f"kernel.core_pattern={want}\n", encoding="utf-8")
    pattern_file().write_text(want)
    dropin_file().parent.mkdir(parents=True, exist_ok=True)
    dropin_file().write_text(f"[Service]\nLimitCORE={CORE_LIMIT}\n", encoding="utf-8")
    run(["systemctl", "daemon-reload"], check=False)
    pid = run(
        ["systemctl", "show", "-p", "MainPID", "--value", "asterisk.service"], check=False
    ).stdout.strip()
    if pid.isdigit() and int(pid) > 0:  # уже работающему Asterisk — без перезапуска
        run(["prlimit", f"--pid={pid}", f"--core={CORE_LIMIT}:{CORE_LIMIT}"], check=False)
    run(["systemctl", "enable", "--now", "nodus-cores.path"], check=False)
    return "Сбор дампов падений Asterisk включён"


def disable() -> str:
    old = core_dir() / ".old_pattern"
    previous = ""
    with contextlib.suppress(OSError):
        previous = old.read_text(encoding="utf-8").strip()
    if previous:
        with contextlib.suppress(OSError):
            pattern_file().write_text(previous)
    sysctl_file().unlink(missing_ok=True)
    dropin_file().unlink(missing_ok=True)
    old.unlink(missing_ok=True)
    run(["systemctl", "daemon-reload"], check=False)
    run(["systemctl", "disable", "--now", "nodus-cores.path"], check=False)
    return "Сбор дампов падений Asterisk выключен (сохранённые дампы остались)"


def _cores(d: Path) -> list[Path]:
    found = [
        p
        for p in d.glob("core.*")
        if not p.name.endswith(SUFFIX) and p.is_file() and not p.is_symlink()
    ]
    return sorted(found, key=lambda p: p.stat().st_mtime)


def _regular(path: Path) -> os.stat_result | None:
    """Обычный файл с одной ссылкой (не ссылка и не устройство); иначе None."""
    try:
        st = path.lstat()
    except OSError:
        return None
    return st if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 else None


def _stable(path: Path) -> bool:
    """Дамп дописан: размер не меняется между проверками."""
    last = -1
    for _ in range(STABLE_TRIES):
        st = _regular(path)
        if st is None:
            return False
        if st.st_size == last:
            return True
        last = st.st_size
        time.sleep(STABLE_WAIT)
    return False


def collect(d: Path) -> int:
    """Перенести новые дампы Asterisk из incoming (пишет недоверенный процесс) в закрытую папку.
    Всё, что не похоже на дамп Asterisk или не является обычным файлом, удаляется."""
    inc = d / INCOMING
    if not inc.is_dir():
        return 0
    moved = 0
    for item in sorted(inc.iterdir()):
        if not ASTERISK_CORE.fullmatch(item.name) or _regular(item) is None:
            if not item.is_dir() or item.is_symlink():
                item.unlink(missing_ok=True)
            continue
        if not _stable(item):
            continue
        target = d / item.name
        os.replace(item, target)  # переносится запись каталога: ссылка осталась бы ссылкой
        if _regular(target) is None:  # подменили между проверкой и переносом
            target.unlink(missing_ok=True)
            continue
        os.chown(target, 0, 0)
        target.chmod(0o600)
        moved += 1
    return moved


def backtrace(core: Path) -> str:
    gdb = shutil.which("gdb")
    head = f"Дамп {core.name}, {core.stat().st_size} байт\n"
    if gdb is None:
        return head + "gdb не установлен: трассировка не снята. Установите пакет gdb.\n"
    r = run(
        [
            "nice",
            "-n",
            "19",
            gdb,
            "-batch",
            "-nx",
            "-ex",
            "set pagination off",
            "-ex",
            "thread apply all bt",
            asterisk_bin(),
            str(core),
        ],
        check=False,
        timeout=GDB_TIMEOUT,
    )
    text = (r.stdout or "") + (("\n" + r.stderr) if r.returncode else "")
    return head + text[:BT_MAX_BYTES]


def prune(d: Path) -> int:
    cores = _cores(d)
    cutoff = time.time() - MAX_AGE_DAYS * 86400
    drop = cores[:-KEEP] if len(cores) > KEEP else []
    drop += [c for c in cores[-KEEP:] if c.stat().st_mtime < cutoff]
    for c in drop:
        c.unlink(missing_ok=True)
        c.with_name(c.name + SUFFIX).unlink(missing_ok=True)
    keep = {c.name + SUFFIX for c in _cores(d)}
    for bt in d.glob("core.*" + SUFFIX):  # трассировки без дампа
        if bt.name not in keep:
            bt.unlink(missing_ok=True)
    return len(drop)


def process() -> str:
    d = core_dir()
    if not d.is_dir():
        return "Папки дампов нет"
    collect(d)
    done = 0
    for core in _cores(d):
        bt = core.with_name(core.name + SUFFIX)
        if bt.exists():
            continue
        tmp = bt.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        tmp.write_text(backtrace(core), encoding="utf-8")
        _share_with_portal(tmp, 0o640)
        tmp.replace(bt)
        done += 1
    removed = prune(d)
    return f"Разобрано дампов: {done}, удалено старых: {removed}"


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    try:
        msg = {"on": enable, "off": disable, "process": process}[cmd]()
    except KeyError:
        print("Использование: cores_apply on|off|process", file=sys.stderr)
        return 2
    except (CoresError, OSError, subprocess.SubprocessError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
