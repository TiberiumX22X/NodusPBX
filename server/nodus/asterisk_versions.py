"""Версии Asterisk рядом: список, сборка из скачанного или загруженного архива, удаление.

Шаг 1 очереди «Обновление Asterisk из портала»: новую версию можно собрать и проверить, но не
включить — работающая версия не меняется. Сборку делает помощник root (deploy/ast-build.sh) в
отдельном юните от пользователя без прав; портал только просит и читает итог (asterisk.json)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess  # noqa: S404
import time
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from nodus import apply_service as ap
from nodus import diag_service as ds
from nodus.models import PsContact, Setting
from nodus.paths import app_root
from nodus.settings_store import get_setting, merge_json

VERSION_RX = re.compile(r"22\.\d{1,3}\.\d{1,3}")
SHA_RX = re.compile(r"[0-9a-f]{64}")
LOG_LINES = 80
SWITCH_WAIT = 300  # секунд на проверку звонков до автоотката


class VersionError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def opt_dir() -> Path:
    return Path(os.environ.get("NODUS_AST_OPT", "/opt/asterisk"))


def catalog_path() -> Path:
    default = app_root() / "deploy" / "asterisk-versions.json"
    return Path(os.environ.get("NODUS_AST_VERSIONS", str(default)))


def catalog() -> dict[str, dict[str, str]]:
    try:
        d = json.loads(catalog_path().read_text())
    except (OSError, ValueError):
        d = {}
    return {"known": dict(d.get("known") or {}), "blocked": dict(d.get("blocked") or {})}


def check_version(version: str) -> str:
    """Номер версии допустим: 22.x.y и не из блок-листа."""
    if not VERSION_RX.fullmatch(version or ""):
        raise VersionError(422, "Версия вида 22.10.1 (ветка 22, три числа)")
    blocked = catalog()["blocked"]
    if version in blocked:
        raise VersionError(409, f"Версия {version} заблокирована: {blocked[version]}")
    return version


def check_version_raw(version: str) -> str:
    """То же для корневых модулей, которым нужно простое исключение."""
    try:
        return check_version(version)
    except VersionError as e:
        raise ValueError(e.message) from e


def active_binary() -> str:
    """Программа Asterisk, которая сейчас в работе: версия по ссылке current или прежняя в /usr."""
    cur = opt_dir() / "current" / "sbin" / "asterisk"
    return str(cur) if cur.is_file() else (shutil.which("asterisk") or "/usr/sbin/asterisk")


def running_version() -> str | None:
    exe = active_binary()
    try:
        out = subprocess.run(  # noqa: S603
            [exe, "-V"],
            capture_output=True,
            text=True,
            timeout=5,  # noqa: S603
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"Asterisk\s+(\d+\.\d+\.\d+)", out)
    return m.group(1) if m else None


def _read(path: Path) -> dict[str, Any]:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def state_dir() -> Path:
    return ap.state_file().parent


def installed() -> list[dict[str, Any]]:
    out = []
    root = opt_dir()
    current = ""
    try:
        current = os.path.basename(os.readlink(root / "current"))
    except OSError:
        pass
    if root.is_dir():
        for p in sorted(root.iterdir()):
            if VERSION_RX.fullmatch(p.name) and (p / "sbin" / "asterisk").is_file():
                rep = _read(state_dir() / f"asterisk-{p.name}.json")
                out.append(
                    {
                        "version": p.name,
                        "current": p.name == current,
                        "built_at": rep.get("built_at"),
                        "checks": rep.get("checks", []),
                        "ok": rep.get("ok"),
                    }
                )
    return out


def build_job() -> dict[str, Any]:
    d = _read(state_dir() / "asterisk.json")
    return {k: d.get(k) for k in ("state", "percent", "stage", "version", "source", "at")}


def build_log() -> str:
    try:
        text = (state_dir() / "asterisk.log").read_text(errors="replace")
    except OSError:
        return ""
    return "\n".join(text.splitlines()[-LOG_LINES:])


def last_report(version: str) -> dict[str, Any]:
    return _read(state_dir() / f"asterisk-{version}.json")


def switch_state() -> dict[str, Any]:
    st = _read(state_dir() / "asterisk-switch.json")
    if st.get("state") == "pending":
        st["seconds_left"] = max(0, int(st.get("deadline", 0)) - int(time.time()))
    return st


def calls_now() -> int | None:
    """Сколько разговоров идёт сейчас (None — Asterisk не ответил)."""
    try:
        out = ds.run_query("calls")["output"]
    except (ds.MaintError, OSError):
        return None
    m = re.search(r"(\d+)\s+active call", out)
    return int(m.group(1)) if m else None


def phones_registered(db: Session) -> int:
    now = int(time.time())
    return (
        db.scalar(
            select(func.count()).select_from(PsContact).where(PsContact.expiration_time > now)
        )
        or 0
    )


def overview(db: Session) -> dict[str, Any]:
    cat = catalog()
    return {
        "running": running_version(),
        "switch": switch_state(),
        "wait": wait_info(db),
        "calls": calls_now(),
        "phones": phones_registered(db),
        "phones_before": ((get_setting(db, "health.state") or {}).get("ast_switch") or {}).get(
            "phones_before"
        ),
        "installed": installed(),
        "known": [{"version": v, "note": n} for v, n in cat["known"].items()],
        "blocked": [{"version": v, "reason": r} for v, r in cat["blocked"].items()],
        "gpg": gpg_state(db),
        "job": build_job(),
        "log": build_log(),
        "helper": ap.helper_installed(),
    }


GPG_KEY_MAX = 65536
GPG_BEGIN, GPG_END = "-----BEGIN PGP PUBLIC KEY BLOCK-----", "-----END PGP PUBLIC KEY BLOCK-----"
FPR_RX = re.compile(r"[0-9A-F]{40}")


def gpg_state(db: Session) -> dict[str, Any]:
    fpr = str(get_setting(db, "asterisk.gpg_fingerprint") or "")
    return {"configured": bool(fpr and get_setting(db, "asterisk.gpg_key")), "fingerprint": fpr}


def set_gpg(db: Session, key: str, fingerprint: str) -> None:
    """Внести ключ и отпечаток. Сам ключ проверяет помощник при сборке (отпечаток совпадает)."""
    fpr = re.sub(r"\s+", "", fingerprint).upper()
    if not FPR_RX.fullmatch(fpr):
        raise VersionError(422, "Отпечаток ключа: 40 символов 0-9 A-F (пробелы допустимы)")
    key = key.strip()
    if len(key) > GPG_KEY_MAX or not key.startswith(GPG_BEGIN) or GPG_END not in key:
        raise VersionError(
            422, f"Нужен открытый ключ в текстовом виде: от «{GPG_BEGIN}» до «{GPG_END}»"
        )
    for k, v in (("asterisk.gpg_key", key), ("asterisk.gpg_fingerprint", fpr)):
        db.execute(update(Setting).where(Setting.key == k).values(value=v))


def clear_gpg(db: Session) -> None:
    for k in ("asterisk.gpg_key", "asterisk.gpg_fingerprint"):
        db.execute(update(Setting).where(Setting.key == k).values(value=""))


def write_gpg_files(db: Session, files: Path) -> bool:
    """Положить ключ и отпечаток рядом с запросом сборки (или убрать, если ключ не задан)."""
    key, fpr = files / "asterisk.gpgkey", files / "asterisk.gpgfpr"
    st = gpg_state(db)
    if not st["configured"]:
        key.unlink(missing_ok=True)
        fpr.unlink(missing_ok=True)
        return False
    key.write_text(str(get_setting(db, "asterisk.gpg_key")), encoding="ascii", errors="ignore")
    fpr.write_text(st["fingerprint"], encoding="ascii")
    return True


def _ensure_free(version: str) -> None:
    if any(i["version"] == version for i in installed()):
        raise VersionError(409, f"Версия {version} уже собрана")
    job = build_job()
    if job.get("state") == "running":
        raise VersionError(409, "Сборка уже идёт, дождитесь завершения")


def request_build(version: str, source: str, sha256: str = "") -> None:
    """Попросить помощника собрать версию; source: download (GitHub) или upload (файл загружен)."""
    check_version(version)
    _ensure_free(version)
    fields: dict[str, Any] = {"ver": version, "src": source}
    if source == "upload":
        if not SHA_RX.fullmatch(sha256):
            raise VersionError(422, "Сумма sha256: 64 символа 0-9 a-f")
        fields["sha"] = sha256
    try:
        ap.submit("ast-build", **fields)
    except ap.ApplyError as e:
        raise VersionError(e.status, e.message) from e


def _switch_guard() -> None:
    if switch_state().get("state") == "pending":
        raise VersionError(409, "Предыдущее переключение ещё не подтверждено")
    if os.path.exists(os.environ.get("NODUS_HA_CONF", "/etc/nodus/ha.conf")):
        raise VersionError(
            409,
            "Станция в паре узлов: версию меняют по порядку для пары (раздел «Пара узлов» ниже)",
        )


WAIT_IDLE_MAX = 1800  # секунд ждать конца разговоров, потом отказаться от переключения


def wait_info(db: Session) -> dict[str, Any] | None:
    """Ожидание тишины перед переключением: {target, since, until} или None."""
    w = (get_setting(db, "health.state") or {}).get("ast_wait") or {}
    return w if w.get("target") else None


def cancel_wait(db: Session) -> None:
    merge_json(db, "health.state", ast_wait={})


def request_switch(db: Session, target: str, force: bool = False, when_idle: bool = False) -> None:
    """Включить собранную версию (или вернуться на прежнюю установку: legacy).
    when_idle — не прерывать разговоры, а дождаться, пока их не останется (до получаса)."""
    _switch_guard()
    if target != "legacy":
        check_version(target)
        item = next((i for i in installed() if i["version"] == target), None)
        if item is None:
            raise VersionError(404, f"Версия {target} не собрана")
        if item["ok"] is not True:
            raise VersionError(409, f"Версия {target} не прошла предпроверку сборки")
        if item["current"]:
            raise VersionError(409, f"Версия {target} уже работает")
    calls = calls_now()
    if calls and when_idle and not force:
        now = int(time.time())
        merge_json(
            db,
            "health.state",
            ast_wait={"target": target, "since": now, "until": now + WAIT_IDLE_MAX},
        )
        return
    if calls and not force:
        raise VersionError(
            409,
            f"Сейчас идёт разговоров: {calls}. Перезапуск Asterisk их прервёт: "
            "дождитесь окончания, выберите «Дождаться окончания разговоров» "
            "или подтвердите прерывание",
        )
    cancel_wait(db)
    merge_json(
        db,
        "health.state",
        ast_switch={"phones_before": phones_registered(db), "calls": calls, "target": target},
    )
    try:
        ap.submit("ast-switch", ver=target, wait=SWITCH_WAIT)
    except ap.ApplyError as e:
        raise VersionError(e.status, e.message) from e


def wait_tick(db: Session) -> str:
    """Проверка раз в полминуты: разговоров нет — включить версию, срок вышел — отказаться.
    Возвращает: '' (нечего делать), 'started', 'expired', 'failed:<причина>'."""
    w = wait_info(db)
    if w is None:
        return ""
    if int(time.time()) > int(w.get("until", 0)):
        cancel_wait(db)
        return "expired"
    calls = calls_now()
    if calls is None or calls > 0:
        return ""
    try:
        request_switch(db, str(w["target"]))
    except VersionError as e:
        cancel_wait(db)
        return f"failed:{e.message}"
    return "started"


def request_decision(action: str) -> None:
    """Подтвердить (ast-confirm) или откатить (ast-revert) переключение."""
    st = switch_state().get("state")
    if action == "ast-confirm" and st not in ("pending", "prepared"):
        raise VersionError(409, "Нет переключения, ожидающего подтверждения")
    if action == "ast-revert" and st not in ("pending", "confirmed", "prepared"):
        raise VersionError(409, "Нет версии, к которой можно вернуться")
    try:
        ap.submit(action)
    except ap.ApplyError as e:
        raise VersionError(e.status, e.message) from e


def request_drop(version: str) -> None:
    if not VERSION_RX.fullmatch(version or ""):
        raise VersionError(422, "Версия вида 22.10.1")
    item = next((i for i in installed() if i["version"] == version), None)
    if item is None:
        raise VersionError(404, "Такой собранной версии нет")
    if item["current"]:
        raise VersionError(409, "Это версия, на которую указывает current: удалить её нельзя")
    if switch_state().get("previous") == version:
        raise VersionError(409, "Это прежняя версия: она нужна для отката, удалить её нельзя")
    try:
        ap.submit("ast-drop", ver=version)
    except ap.ApplyError as e:
        raise VersionError(e.status, e.message) from e
