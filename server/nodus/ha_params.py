"""Проверка параметров пары узлов для помощника root: python -m nodus.ha_params IN ARGS ENV.

IN — JSON от портала (не доверяется), ARGS — аргументы `nodus-ha init`, по одному на строку,
ENV — проверенный текст nodus.env главного узла (для подключения второго)."""

from __future__ import annotations

import json
import re
import sys
from typing import Any

from nodus.ha import HaConfig, HaError, check_config

ENV_LINE = re.compile(r"[A-Z][A-Z0-9_]{0,63}=[^\r\n\x00]{0,1000}")


def init_args(d: dict[str, Any]) -> list[str]:
    try:
        c = HaConfig(
            node_name=str(d["node_name"]), self_address=str(d["self_address"]),
            peer_address=str(d["peer_address"]), vip=str(d["vip"]), interface=str(d["interface"]),
            vip_prefix=int(d.get("vip_prefix", 24)), vrrp_id=int(d.get("vrrp_id", 51)),
            priority=int(d.get("priority", 100)), auth_pass=str(d.get("auth_pass", "")),
            watch=str(d.get("watch", "")),
        )  # fmt: skip
    except (KeyError, ValueError, TypeError) as e:
        raise HaError(f"параметры пары неполные или неверные: {e}") from e
    if not re.fullmatch(r"[A-Za-z0-9]{4,8}", c.auth_pass):
        raise HaError("пароль VRRP: 4–8 латинских букв и цифр")
    check_config(c)
    return [
        f"--node-name={c.node_name}", f"--self-address={c.self_address}",
        f"--peer-address={c.peer_address}", f"--vip={c.vip}", f"--interface={c.interface}",
        f"--vip-prefix={c.vip_prefix}", f"--priority={c.priority}", f"--vrrp-id={c.vrrp_id}",
        f"--auth-pass={c.auth_pass}", f"--watch={c.watch}",
    ]  # fmt: skip


def env_text(d: dict[str, Any]) -> str:
    raw = d.get("env")
    if raw in (None, ""):
        return ""
    lines = [ln for ln in str(raw).splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not all(ENV_LINE.fullmatch(ln) for ln in lines):
        raise HaError("в ключах главного узла есть недопустимые строки")
    if not any(ln.startswith("NODUS_SECRET_KEY=") for ln in lines):
        raise HaError("в ключах главного узла нет NODUS_SECRET_KEY")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    try:
        d = json.loads(open(argv[0], encoding="utf-8").read())
        if not isinstance(d, dict):
            raise HaError("файл параметров не объект")
        args, env = init_args(d), env_text(d)
    except (OSError, ValueError, HaError) as e:
        print(f"ошибка: {e}", file=sys.stderr)
        return 1
    with open(argv[1], "w", encoding="utf-8") as f:
        f.write("\n".join(args) + "\n")
    with open(argv[2], "w", encoding="utf-8") as f:
        f.write(env)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
