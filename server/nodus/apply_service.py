"""Задания для помощника с правами root: применение сети, обновление, откат, восстановление.

Портал работает без прав root, поэтому только кладёт файл-запрос в свою папку; системная служба
(deploy/nodus-apply.path → root-helper.sh, от root) выполняет действие из белого списка и пишет итог
в папку, которую портал лишь читает. Подробнее: docs/APPLY.md и docs/UPDATE.md.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from nodus import clock
from nodus.settings_store import get_setting

# Настройки, для которых нужен перезапуск Asterisk.
KEYS = (
    "network.sip_bind", "network.wan_address", "network.local_nets",
    "network.rtp_start", "network.rtp_end",
    "sip.udp_port", "sip.tcp_port", "sip.tls_port", "sip.dscp_signaling",
)  # fmt: skip
ACTIONS = (
    "apply-network", "update", "rollback", "restore", "list",
    "ha-create", "ha-join", "ha-start", "ha-switchover", "ha-follow", "ha-rejoin",
    "archive-mount", "archive-unmount", "tls-apply", "service-restart", "reboot",
    "os-network", "os-system", "os-confirm", "os-revert",
    "vip-save", "vip-activate", "vip-deactivate", "vip-confirm", "vip-revert",
    "fw-apply", "fw-confirm", "fw-revert", "fw-disable", "cores-on", "cores-off",
    "ast-build", "ast-drop", "ast-switch", "ast-confirm", "ast-revert",
    "ast-prepare", "peer-ast",
)  # fmt: skip
STALE = timedelta(hours=3)  # «выполняется» дольше этого — служба, видимо, прервана


class ApplyError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def req_dir() -> Path:
    return Path(os.environ.get("NODUS_APPLY_DIR", "/var/lib/nodus-apply"))


def files_dir() -> Path:
    return req_dir() / "files"


def state_file() -> Path:
    return Path(os.environ.get("NODUS_APPLY_STATE", "/var/lib/nodus-apply-state/status.json"))


def kept_dir() -> Path:
    """Каталог помощника (пишет root): архив последнего установленного обновления."""
    return state_file().parent


def fingerprint(db: Session) -> str:
    data = {k: get_setting(db, k) for k in KEYS}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def helper_installed() -> bool:
    d = req_dir()
    return d.is_dir() and os.access(d, os.W_OK)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def job() -> dict[str, Any]:
    """Текущее или последнее задание помощника."""
    st = _read_json(state_file())
    queued = (req_dir() / "request").exists()
    state = "running" if queued else str(st.get("state") or "none")
    message = st.get("message")
    action = st.get("action")
    if queued:
        # запрос не взят помощником: в файле состояния итог прошлого задания, его не показываем
        try:
            action = json.loads((req_dir() / "request").read_text()).get("action")
        except (OSError, ValueError, AttributeError):
            action = None
        message = "Запрос принят, помощник сейчас его выполнит"
    if state == "running" and not queued and st.get("at"):
        try:
            started = datetime.fromisoformat(str(st["at"]))
            if clock.utcnow() - started.astimezone(clock.utcnow().tzinfo) > STALE:
                state, message = "failed", "Операция не завершилась (служба была прервана)"
        except ValueError:
            pass
    return {
        "state": state,
        "action": action,
        "at": None if queued else st.get("at"),
        "message": message,
        "progress": None if queued else progress(state),
    }


_STEP = re.compile(r"^== \[(\d{1,3})%\] (.+)$")


def progress(state: str) -> dict[str, Any] | None:
    """Ход обновления или отката по строкам «== [N%] этап» в журнале помощника."""
    if state == "none":
        return None
    try:
        with state_file().with_name("last.log").open("rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 20000))
            text = f.read().decode(errors="replace")
    except OSError:
        return None
    found = None
    for line in text.splitlines():
        m = _STEP.match(line.strip())
        if m:
            found = {"percent": min(100, int(m.group(1))), "stage": m.group(2)[:120]}
    if found is None:
        return None
    if state == "ok":
        found["percent"] = 100
    return found


def status(db: Session) -> dict[str, Any]:
    st = _read_json(state_file())
    j = job()
    return {
        "helper": helper_installed(),
        **j,
        "pending": st.get("applied") != fingerprint(db),
    }


def versions() -> dict[str, Any]:
    d = _read_json(state_file().with_name("versions.json"))
    return {"versions": d.get("versions", []), "history": d.get("history", [])}


def log_tail(lines: int = 200) -> str:
    try:
        text = state_file().with_name("last.log").read_text(errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-lines:])


def submit(action: str, **fields: Any) -> None:
    if action not in ACTIONS:
        raise ApplyError(400, "Неизвестное действие")
    if not helper_installed():
        raise ApplyError(
            503,
            "Служба применения не установлена: обновите станцию установщиком (update.sh) "
            "из консоли один раз, дальше всё делается из портала",
        )
    target = req_dir() / "request"
    if target.exists() or job()["state"] == "running":
        raise ApplyError(409, "Другая операция ещё выполняется, дождитесь завершения")
    tmp = req_dir() / "request.tmp"
    tmp.write_text(json.dumps({"action": action, **fields}))
    os.replace(tmp, target)


def request(db: Session) -> None:
    """Применить сетевые настройки (перезапуск Asterisk)."""
    fp = fingerprint(db)
    if not re.fullmatch(r"[0-9a-f]{16}", fp):  # pragma: no cover
        raise ApplyError(500, "Не удалось вычислить состояние настроек")
    submit("apply-network", fp=fp)
