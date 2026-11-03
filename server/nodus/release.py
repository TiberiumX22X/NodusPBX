"""Архив обновления: осмотр, подпись, безопасная распаковка.

Используется порталом (показать, что за архив) и помощником от root
(проверить подпись и распаковать).
Подпись — Ed25519 по SHA-256 архива; открытый ключ лежит в deploy/release.pub установленной версии.
Команды: python -m nodus.release keygen|sign|verify|extract|inspect.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import re
import sys
import tarfile
from pathlib import Path, PurePosixPath
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

MAX_MEMBERS = 20000
MAX_UNPACKED = 2 << 30  # 2 ГБ
VERSION_RE = re.compile(r'__version__\s*=\s*"([^"]{1,32})"')
MIGRATION_RE = re.compile(r"^migrations/versions/(\d{4})_[A-Za-z0-9_]+\.py$")


class ReleaseError(Exception):
    pass


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _members(tar: tarfile.TarFile) -> tuple[list[tarfile.TarInfo], str]:
    items = tar.getmembers()
    if not items or len(items) > MAX_MEMBERS:
        raise ReleaseError("Архив пустой или слишком большой")
    top = ""
    total = 0
    for m in items:
        p = PurePosixPath(m.name)
        if p.is_absolute() or ".." in p.parts or not p.parts:
            raise ReleaseError(f"Недопустимый путь в архиве: {m.name}")
        if not (m.isfile() or m.isdir()):
            raise ReleaseError(f"В архиве есть ссылка или спецфайл: {m.name}")
        first = p.parts[0]
        if top and first != top:
            raise ReleaseError("В архиве должна быть одна верхняя папка")
        top = first
        total += m.size
    if total > MAX_UNPACKED:
        raise ReleaseError("Распакованный размер слишком велик")
    return items, top


def inspect(path: Path) -> dict[str, Any]:
    """Версия, сборка и последняя миграция из архива, ничего не распаковывая."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            items, top = _members(tar)
            names = {m.name: m for m in items if m.isfile()}
            if f"{top}/deploy/update.sh" not in names or f"{top}/alembic.ini" not in names:
                raise ReleaseError("Это не архив NodusPBX: нет deploy/update.sh или alembic.ini")
            version = build = None
            init = names.get(f"{top}/server/nodus/__init__.py")
            if init is not None and (f := tar.extractfile(init)) is not None:
                m = VERSION_RE.search(f.read(4096).decode("utf-8", "replace"))
                version = m.group(1) if m else None
            b = names.get(f"{top}/BUILD")
            if b is not None and (f := tar.extractfile(b)) is not None:
                build = f.read(200).decode("utf-8", "replace").strip() or None
            heads = [m.group(1) for n in names if (m := MIGRATION_RE.match(n[len(top) + 1 :]))]
            return {
                "top": top,
                "version": version,
                "build": build,
                "migration": max(heads) if heads else None,
                "files": len(names),
                "signed_key": f"{top}/deploy/release.pub" in names,
            }
    except (tarfile.TarError, OSError, EOFError) as e:
        raise ReleaseError(f"Архив не читается: {e}") from e


def safe_extract(path: Path, dest: Path) -> Path:
    """Распаковать после проверки путей; возвращает папку проекта внутри dest."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            _, top = _members(tar)
            tar.extractall(dest, filter="data")  # noqa: S202 (пути проверены выше, фильтр data)
    except (tarfile.TarError, OSError, EOFError) as e:
        raise ReleaseError(f"Распаковка не удалась: {e}") from e
    return dest / top


# ---- подпись ---------------------------------------------------------------------------------


def key_configured(pub_file: Path) -> bool:
    try:
        return len(pub_file.read_text().strip()) > 0
    except OSError:
        return False


def _load_public(pub_file: Path) -> Ed25519PublicKey:
    try:
        return Ed25519PublicKey.from_public_bytes(base64.b64decode(pub_file.read_text().strip()))
    except (OSError, ValueError) as e:
        raise ReleaseError(f"Открытый ключ не читается: {e}") from e


def verify(pub_file: Path, archive: Path, sig_file: Path) -> None:
    try:
        sig = base64.b64decode(sig_file.read_text().strip())
    except (OSError, ValueError) as e:
        raise ReleaseError("Файл подписи не читается") from e
    try:
        _load_public(pub_file).verify(sig, sha256_of(archive).encode())
    except InvalidSignature as e:
        raise ReleaseError("Подпись не совпала: архив изменён или подписан не тем ключом") from e


def keygen(priv_out: Path, pub_out: Path) -> None:
    k = Ed25519PrivateKey.generate()
    priv_out.write_bytes(
        base64.b64encode(k.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
    )
    priv_out.chmod(0o600)
    pub_out.write_bytes(
        base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))
    )


def sign(priv_file: Path, archive: Path, sig_out: Path) -> None:
    try:
        k = Ed25519PrivateKey.from_private_bytes(base64.b64decode(priv_file.read_text().strip()))
    except (OSError, ValueError) as e:
        raise ReleaseError(f"Закрытый ключ не читается: {e}") from e
    sig_out.write_bytes(base64.b64encode(k.sign(sha256_of(archive).encode())))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="nodus.release")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("keygen")
    g.add_argument("private")
    g.add_argument("public")
    s = sub.add_parser("sign")
    s.add_argument("private")
    s.add_argument("archive")
    s.add_argument("sig")
    v = sub.add_parser("verify")
    v.add_argument("public")
    v.add_argument("archive")
    v.add_argument("sig")
    e = sub.add_parser("extract")
    e.add_argument("archive")
    e.add_argument("dest")
    i = sub.add_parser("inspect")
    i.add_argument("archive")
    a = p.parse_args(argv)
    try:
        if a.cmd == "keygen":
            keygen(Path(a.private), Path(a.public))
        elif a.cmd == "sign":
            sign(Path(a.private), Path(a.archive), Path(a.sig))
        elif a.cmd == "verify":
            verify(Path(a.public), Path(a.archive), Path(a.sig))
        elif a.cmd == "extract":
            print(safe_extract(Path(a.archive), Path(a.dest)))
        else:
            print(inspect(Path(a.archive)))
    except ReleaseError as err:
        print(f"Ошибка: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
