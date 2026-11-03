"""Канал управления соседним узлом пары: SSH с отдельным ключом и закрытым списком команд.

Зачем: портал резервного узла не работает (база там только для чтения), а версию Asterisk нужно
собрать и подготовить на обоих узлах. Как устроено:
- ключ пары (Ed25519) создаёт портал главного узла и кладёт в базу зашифрованным (station_secrets,
  `ha.peer_ssh`); база реплицируется, поэтому ключ есть на обоих узлах;
- раз в 10 секунд проверка nodus-ha (root) на каждом узле запускает `tick`: пишет ключ в
  /etc/nodus/peer-ast.key и строку в authorized_keys root с ограничениями (`command=` шлюз,
  `restrict`, `from=` адрес соседа), затем спрашивает у соседа состояние;
- шлюз (deploy/peer-gate.sh) исполняет только `status` и `request <build|prepare|drop> <версия>`,
  `request confirm|revert|follow`: запрос кладётся в очередь помощника соседа, как из его портала.
Произвольных команд канал не принимает; выключение — удаление секрета в портале.
"""

from __future__ import annotations

import json
import os
import re
import subprocess  # noqa: S404
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from nodus import apply_service as ap
from nodus import asterisk_versions as av
from nodus import secrets_store
from nodus.paths import app_root

STORE_KEY = "ha.peer_ssh"
MARK = "nodus-peer"
TICK_EVERY = 10  # секунд
KINDS = {
    "build": "ast-build",
    "prepare": "ast-prepare",
    "drop": "ast-drop",
    "confirm": "ast-confirm",
    "revert": "ast-revert",
    "follow": "ha-follow",
}
COMMAND_RX = re.compile(
    r"status|request (?:(?:build|prepare|drop) 22\.\d{1,3}\.\d{1,3}"
    r"|confirm|revert|follow)"
)


class PeerError(Exception):
    pass


def _path(env: str, default: str) -> Path:
    return Path(os.environ.get(env, default))


def key_file() -> Path:
    return _path("NODUS_PEER_KEY", "/etc/nodus/peer-ast.key")


def known_hosts() -> Path:
    return _path("NODUS_PEER_KNOWN", "/etc/nodus/peer-ast.known_hosts")


def auth_file() -> Path:
    return _path("NODUS_PEER_AUTH", "/root/.ssh/authorized_keys")


def result_file() -> Path:
    return _path("NODUS_PEER_RESULT", "/run/nodus-ha/peer-ast.json")


def gate_path() -> str:
    default = app_root() / "deploy" / "peer-gate.sh"
    return os.environ.get("NODUS_PEER_GATE", str(default))


# ---- ключ пары (сторона портала главного узла) -------------------------------------------------


def generate_pair() -> dict[str, str]:
    from cryptography.hazmat.primitives import serialization  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: PLC0415

    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.OpenSSH,
        serialization.NoEncryption(),
    ).decode()
    public = (
        key.public_key()
        .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
        .decode()
    )
    return {"private": private, "public": f"{public} {MARK}"}


def enable(db: Session, user_id: int | None = None) -> None:
    if secrets_store.has(db, STORE_KEY):
        return
    secrets_store.put(db, STORE_KEY, json.dumps(generate_pair()), user_id)


def disable(db: Session) -> None:
    secrets_store.drop(db, STORE_KEY)


def enabled(db: Session) -> bool:
    return secrets_store.has(db, STORE_KEY)


# ---- установка ключа и ограничений на узле (root) ----------------------------------------------


def _write(path: Path, text: str, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    tmp.chmod(mode)
    tmp.replace(path)


def auth_line(public: str, peer_address: str) -> str:
    if not re.fullmatch(r"[0-9A-Fa-f:.]{3,45}", peer_address):
        raise PeerError("Недопустимый адрес соседа")
    if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]+ " + MARK, public):
        raise PeerError("Недопустимый публичный ключ")
    return f'command="{gate_path()}",restrict,from="{peer_address}" {public}'


def install(secret: str | None, peer_address: str) -> str:
    """Привести узел в соответствие с секретом: ключ и строка authorized_keys есть или убраны."""
    auth = auth_file()
    others = [
        ln
        for ln in (auth.read_text().splitlines() if auth.exists() else [])
        if not ln.rstrip().endswith(f" {MARK}")
    ]
    if not secret:
        key_file().unlink(missing_ok=True)
        if auth.exists():
            _write(auth, "\n".join(others) + ("\n" if others else ""), 0o600)
        return "off"
    d = json.loads(secret)
    line = auth_line(str(d["public"]), peer_address)
    if not key_file().exists() or key_file().read_text() != d["private"]:
        _write(key_file(), d["private"], 0o600)
    _write(auth, "\n".join([*others, line]) + "\n", 0o600)
    auth.parent.chmod(0o700)
    return "on"


# ---- клиент (root) ----------------------------------------------------------------------------


def ask(peer_address: str, command: str, timeout: int = 30) -> str:
    if not COMMAND_RX.fullmatch(command):
        raise PeerError("Команда не из списка допустимых")
    if not key_file().exists():
        raise PeerError("Канал управления соседом не включён")
    ssh = os.environ.get("NODUS_PEER_SSH", "ssh")
    args = [
        ssh,
        "-i",
        str(key_file()),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=accept-new",
        "-o",
        f"UserKnownHostsFile={known_hosts()}",
        "-o",
        "ConnectTimeout=5",
        f"root@{peer_address}",
        command,
    ]
    try:
        r = subprocess.run(  # noqa: S603
            args,
            capture_output=True,
            text=True,
            timeout=timeout,  # noqa: S603
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as e:
        raise PeerError(f"Нет связи с соседом: {e}") from e
    if r.returncode != 0:
        raise PeerError((r.stderr or r.stdout).strip()[-300:] or f"ssh вернул {r.returncode}")
    return r.stdout.strip()


def poll(peer_address: str) -> dict[str, Any]:
    res: dict[str, Any] = {"at": int(time.time())}
    try:
        res["data"] = json.loads(ask(peer_address, "status"))
        res["ok"] = True
    except (PeerError, ValueError) as e:
        res.update(ok=False, error=str(e)[:300])
    _write(result_file(), json.dumps(res, ensure_ascii=False), 0o644)
    return res


def read_peer() -> dict[str, Any] | None:
    try:
        d = json.loads(result_file().read_text())
    except (OSError, ValueError):
        return None
    d["age_seconds"] = max(0, int(time.time()) - int(d.get("at", 0)))
    return d


# ---- сторона соседа: то, что исполняет шлюз ----------------------------------------------------


def local_status() -> dict[str, Any]:
    from nodus import ast_switch as sw  # noqa: PLC0415

    return {
        "running": av.running_version(),
        "installed": [
            {"version": i["version"], "ok": i["ok"], "current": i["current"]}
            for i in av.installed()
        ],
        "build": av.build_job(),
        "switch": {k: sw.read_state().get(k) for k in ("state", "active", "previous", "message")},
        "job": {k: ap.job().get(k) for k in ("state", "action", "message")},
        "helper": ap.helper_installed(),
    }


def local_pg_state() -> str:
    try:
        return str(_node().local_state())
    except Exception:  # noqa: BLE001  # конфигурации нет или база недоступна — не главный
        return "down"


def local_request(kind: str, version: str = "") -> None:
    action = KINDS.get(kind)
    if action is None:
        raise PeerError("Неизвестная команда")
    if kind in ("build", "prepare", "drop"):
        try:
            av.check_version(version)
        except av.VersionError as e:
            raise PeerError(e.message) from e
    if kind == "follow":
        # файл состояния обновляет keepalived: на остановленном узле он устарел, поэтому
        # смотрим на саму базу
        if local_pg_state() == "primary":
            raise PeerError("Этот узел сейчас главный: следовать за соседом ему нельзя")
    fields: dict[str, Any] = {}
    if kind == "build":
        fields = {"ver": version, "src": "download"}
    elif kind in ("prepare", "drop"):
        fields = {"ver": version}
    try:
        ap.submit(action, **fields)
    except ap.ApplyError as e:
        raise PeerError(e.message) from e


def gate(command: str) -> int:
    """Точка входа шлюза: command — SSH_ORIGINAL_COMMAND."""
    if not COMMAND_RX.fullmatch(command or ""):
        print("Команда не из списка допустимых", file=sys.stderr)
        return 2
    try:
        if command == "status":
            print(json.dumps(local_status(), ensure_ascii=False))
        else:
            parts = command.split()[1:]
            local_request(parts[0], parts[1] if len(parts) > 1 else "")
            print("принято")
    except PeerError as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


# ---- сторона портала: состояние пары и просьбы соседу ------------------------------------------


def ha_configured() -> bool:
    return os.path.exists(os.environ.get("NODUS_HA_CONF", "/etc/nodus/ha.conf"))


def pair_overview(db: Session) -> dict[str, Any]:
    from nodus import ha  # noqa: PLC0415

    st = ha.read_status()
    return {
        "configured": ha_configured(),
        "role": (st or {}).get("local"),
        "peer_address": (st or {}).get("peer_address"),
        "enabled": enabled(db),
        "peer": read_peer(),
        "switch": av.switch_state(),
    }


def request_peer(db: Session, kind: str, version: str = "") -> None:
    """Попросить соседний узел (через помощника root этого узла и канал SSH)."""
    if not ha_configured():
        raise av.VersionError(409, "Пара узлов не настроена")
    if not enabled(db):
        raise av.VersionError(409, "Канал управления соседом не включён")
    peer = read_peer()
    if not peer or not peer.get("ok") or peer.get("age_seconds", 999) > 60:
        raise av.VersionError(409, "Сосед сейчас не отвечает по каналу управления")
    if kind not in KINDS:
        raise av.VersionError(422, "Неизвестная команда соседу")
    if kind in ("build", "prepare", "drop"):
        av.check_version(version)
    if kind == "follow":
        from nodus import ha  # noqa: PLC0415

        st = ha.read_status() or {}
        if st.get("local") != "primary" or st.get("peer") in ("primary", "standby"):
            raise av.VersionError(409, "Следовать соседу можно, только если он остановлен, "
                                       "а этот узел главный")  # fmt: skip
    try:
        ap.submit("peer-ast", pcmd=f"{kind}_{version}" if version else kind)
    except ap.ApplyError as e:
        raise av.VersionError(e.status, e.message) from e


# ---- запуск из nodus-ha и помощника ------------------------------------------------------------


def _node() -> Any:
    from nodus import ha  # noqa: PLC0415

    return ha.Node(ha.HaConfig.load())


def tick() -> str:
    """Одна проверка узла: привести ключ и ограничения в порядок, опросить соседа."""
    from nodus.db import make_engine  # noqa: PLC0415

    n = _node()
    os.environ.update({k: v for k, v in n.env.items() if k.startswith("NODUS_")})
    with Session(make_engine()) as db:
        secret = secrets_store.get(db, STORE_KEY)
    state = install(secret, n.c.peer_address)
    if state == "on":
        poll(n.c.peer_address)
    else:
        result_file().unlink(missing_ok=True)
    return state


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    try:
        if cmd == "tick":
            print(tick())
        elif cmd == "ask":
            print(ask(_node().c.peer_address, " ".join(argv[1:])))
            poll(_node().c.peer_address)
        elif cmd == "gate":
            return gate(" ".join(argv[1:]))
        else:
            raise PeerError("Неизвестная команда")
    except (PeerError, OSError, ValueError, KeyError) as e:
        print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
