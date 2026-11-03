"""Проверка параметров хранилища для помощника root.

python -m nodus.mount_params IN FSTAB_LINE_OUT CRED_OUT CRED_PATH MOUNTPOINT
IN — JSON от портала (не доверяется). Пишет строку fstab (и файл учётных данных для SMB, 0600);
первой строкой печатает тип (smb|nfs)."""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

HOST = re.compile(r"[A-Za-z0-9_.-]{1,128}")
USER = re.compile(r"[A-Za-z0-9_.\\-]{1,128}")
SMB_SHARE = re.compile(r"[A-Za-z0-9_.$-]{1,80}(/[A-Za-z0-9_.-]{1,80}){0,5}")
NFS_PATH = re.compile(r"/[A-Za-z0-9_./-]{1,200}")
MOUNTPOINT = re.compile(r"/[A-Za-z0-9_./-]{1,200}")


class ParamError(ValueError):
    pass


def build(d: dict[str, Any], cred_path: str, mp: str) -> tuple[str, str, str | None]:
    """Возвращает (тип, строка fstab, содержимое файла учётных данных или None)."""
    typ, host, share = (str(d.get(k, "")) for k in ("type", "host", "share"))
    user, password = str(d.get("user", "")), str(d.get("password", ""))
    if typ not in ("smb", "nfs"):
        raise ParamError("тип хранилища: smb или nfs")
    if not HOST.fullmatch(host) or host.startswith("-"):
        raise ParamError("адрес сервера: латиница, цифры, точка, - и _")
    if not MOUNTPOINT.fullmatch(mp) or ".." in mp.split("/"):
        raise ParamError("недопустимая точка подключения")
    if typ == "nfs":
        if not NFS_PATH.fullmatch(share) or ".." in share.split("/"):
            raise ParamError("NFS: путь экспорта вида /volume1/pbx")
        opts = "nofail,_netdev,soft,timeo=100,retrans=2,x-systemd.mount-timeout=30"
        return typ, f"{host}:{share} {mp} nfs {opts} 0 0", None
    if not SMB_SHARE.fullmatch(share) or ".." in share.split("/"):
        raise ParamError("SMB: имя общей папки без пробелов")
    if not USER.fullmatch(user):
        raise ParamError("SMB: нужен пользователь (латиница, цифры, . _ - \\)")
    if "\n" in password or "\r" in password or "\x00" in password:
        raise ParamError("в пароле нельзя использовать переводы строк")
    opts = (f"credentials={cred_path},uid=nodus,gid=nodus,file_mode=0660,dir_mode=0770,"
            "nofail,_netdev,x-systemd.mount-timeout=30")  # fmt: skip
    return typ, f"//{host}/{share} {mp} cifs {opts} 0 0", f"username={user}\npassword={password}\n"


def main(argv: list[str]) -> int:
    try:
        d = json.loads(open(argv[0], encoding="utf-8").read())
        if not isinstance(d, dict):
            raise ParamError("файл параметров не объект")
        typ, line, cred = build(d, argv[3], argv[4])
    except (OSError, ValueError) as e:
        print(f"ошибка: {e}", file=sys.stderr)
        return 1
    with open(argv[1], "w", encoding="utf-8") as f:
        f.write(line + "\n")
    if cred is not None:
        fd = os.open(argv[2], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cred)
    print(typ)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
