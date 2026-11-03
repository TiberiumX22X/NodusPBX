"""Сетевая защита от root: загрузка правил nftables с автооткатом, подтверждение, откат, запуск.

Запускает помощник (deploy/root-helper.sh):
python -m nodus.fw_apply apply|confirm|revert|disable|boot.
Правила — отдельная таблица `inet nodus_fw`; чужие таблицы не трогаются. Порядок: проверка текста
(`nft -c`) -> копия прежних правил -> таймер отката -> загрузка. Если подтверждения из портала нет,
таймер удаляет новые правила (или возвращает прежние). После перезагрузки служба `boot` откатывает
неподтверждённые правила либо загружает подтверждённые. Текст правил — не доверенный: проверяется
здесь заново.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

TABLE = "nodus_fw"
TIMER_UNIT = "nodus-fw-rollback"
MIN_WAIT, MAX_WAIT = 30, 900
STATE_DIR = Path(os.environ.get("NODUS_OS_STATE", "/var/lib/nodus-apply-state"))
KEEP_DIR = Path(os.environ.get("NODUS_FW_DIR", "/etc/nodus"))
NFT = os.environ.get("NODUS_NFT", "nft")

ALLOWED_CHARS = re.compile(r"[A-Za-z0-9_ .,:/{}()@\"\-;\n]+")
FORBIDDEN = re.compile(
    r"\b(include|flush|delete|destroy|define|table|nat|masquerade|redirect|dnat|snat|queue|"
    r"jump|goto|ruleset|reject|log|ct helper|tproxy|dup|fwd)\b"
)
HEAD = f"add table inet {TABLE}\ndelete table inet {TABLE}\ntable inet {TABLE} {{\n"


class FwError(Exception):
    pass


def run(
    args: list[str], check: bool = True, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(  # noqa: S603
        args,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,  # noqa: S603
        input=stdin,
    )
    if check and r.returncode != 0:
        raise FwError(f"{' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def _state_file() -> Path:
    return STATE_DIR / "firewall.json"


def read_state() -> dict[str, Any]:
    try:
        d = json.loads(_state_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(**fields: Any) -> dict[str, Any]:
    st = read_state() | fields
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _state_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.chmod(0o644)
    tmp.replace(_state_file())
    return st


def keep_file() -> Path:
    return KEEP_DIR / "firewall.nft"


def validate_body(body: str) -> str:
    if not body.strip() or len(body) > 200_000:
        raise FwError("Правила пусты или слишком велики")
    if not ALLOWED_CHARS.fullmatch(body):
        raise FwError("В правилах недопустимые символы")
    if FORBIDDEN.search(body):
        raise FwError("В правилах недопустимое слово")
    if len(re.findall(r"^\s*chain input \{", body, re.M)) != 1:
        raise FwError("Нужна ровно одна цепочка input")
    if "hook input" not in body or body.count("{") != body.count("}"):
        raise FwError("Правила записаны неверно")
    return HEAD + body.rstrip() + "\n}\n"


def present() -> bool:
    return run([NFT, "list", "table", "inet", TABLE], check=False).returncode == 0


def snapshot() -> str:
    r = run([NFT, "list", "table", "inet", TABLE], check=False)
    return r.stdout if r.returncode == 0 else ""


def load_text(text: str) -> None:
    run([NFT, "-f", "-"], stdin=text)


def _drop_table() -> None:
    run([NFT, "delete", "table", "inet", TABLE], check=False)


def _restore(old: str) -> None:
    if old:
        load_text(f"add table inet {TABLE}\ndelete table inet {TABLE}\n{old}")
    else:
        _drop_table()


def apply(path: str, wait: int) -> str:
    st = read_state()
    if st.get("state") == "pending":
        raise FwError("Предыдущие правила ещё не подтверждены")
    if shutil.which(NFT) is None:
        raise FwError("На станции нет nftables: установите пакет nftables")
    wait = max(MIN_WAIT, min(MAX_WAIT, int(wait)))
    text = validate_body(Path(path).read_text(encoding="utf-8"))
    run([NFT, "-c", "-f", "-"], stdin=text)  # проверка без загрузки
    old = snapshot()
    deadline = int(time.time()) + wait
    write_state(state="pending", deadline=deadline, at=int(time.time()), old=old,
                new=text, message="")  # fmt: skip
    try:
        # служба прошлого таймера, если упала, остаётся загруженной и мешает создать новую
        run(
            ["systemctl", "reset-failed", f"{TIMER_UNIT}.service", f"{TIMER_UNIT}.timer"],
            check=False,
        )
        run(["systemd-run", f"--unit={TIMER_UNIT}", f"--on-active={wait}s",
             "--description=NodusPBX: откат сетевой защиты без подтверждения",
             sys.executable, "-m", "nodus.fw_apply", "revert", "--auto"])  # fmt: skip
        load_text(text)
    except Exception as e:
        run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
        _restore(old)
        write_state(state="failed", message=str(e)[:300])
        raise FwError(f"Не удалось применить, прежнее состояние возвращено: {e}") from e
    return f"Правила применены. Подтвердите в течение {wait} с, иначе они будут сняты"


def confirm() -> str:
    st = read_state()
    if st.get("state") != "pending":
        raise FwError("Нет правил, ожидающих подтверждения")
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    KEEP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = keep_file().with_suffix(".tmp")
    tmp.write_text(str(st.get("new", "")), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(keep_file())
    write_state(state="confirmed", message="Подтверждено", confirmed_at=int(time.time()),
                old="", enabled=True)  # fmt: skip
    return "Сетевая защита включена"


def revert(auto: bool = False) -> str:
    st = read_state()
    if st.get("state") != "pending":
        if auto:
            return "Откат не нужен"
        raise FwError("Нет правил для отката")
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    _restore(str(st.get("old", "")))
    write_state(state="rolled_back", old="",
                message="Подтверждения не было, правила сняты" if auto else "Снято вручную",
                rolled_back_at=int(time.time()))  # fmt: skip
    return "Прежнее состояние восстановлено"


def disable() -> str:
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    _drop_table()
    keep_file().unlink(missing_ok=True)
    write_state(state="disabled", message="Сетевая защита выключена", old="", enabled=False)
    return "Сетевая защита выключена"


def boot() -> str:
    """При запуске сервера: неподтверждённое снять, подтверждённое загрузить."""
    st = read_state()
    if st.get("state") == "pending":
        return revert(auto=True)
    if st.get("enabled") and keep_file().is_file():
        load_text(keep_file().read_text(encoding="utf-8"))
        return "Правила сетевой защиты загружены"
    return "Сетевая защита не включена"


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    try:
        if cmd == "apply":
            params = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
            msg = apply(argv[1], int(params.get("wait", 120)))
        elif cmd == "confirm":
            msg = confirm()
        elif cmd == "revert":
            msg = revert(auto="--auto" in argv)
        elif cmd == "disable":
            msg = disable()
        elif cmd == "boot":
            msg = boot()
        else:
            raise FwError("Неизвестная команда")
    except (FwError, OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
