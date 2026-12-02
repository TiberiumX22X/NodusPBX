"""Independent portal/provisioning listeners; defaults are seeded by migration 0068."""

import json
import os
import re
from pathlib import Path

from sqlalchemy.orm import Session

from nodus.settings_store import get_setting


def portal_port(db: Session) -> int:
    return int(get_setting(db, "portal.port"))


def provisioning_port(db: Session) -> int:
    return int(get_setting(db, "provisioning.http_port"))


def materialize_provisioning(db: Session, path: Path) -> None:
    from nodus.tls_service import _write

    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, f"NODUS_PROVISION_PORT={provisioning_port(db)}\n", 0o644)


def migrate_firewall(db: Session, backup: Path) -> None:
    """Split the legacy web port without applying any staged network-policy edits."""
    from nodus import fw_apply as fw

    state = fw.read_state()
    if state.get("state") == "pending":
        raise fw.FwError("Сначала подтвердите или отмените ожидающие правила сети")
    if not state.get("enabled") or not fw.keep_file().is_file():
        return
    old_port = int(os.environ.get("NODUS_PORT", "8000"))
    targets = sorted({portal_port(db), provisioning_port(db)})
    saved = fw.keep_file().read_text(encoding="utf-8")
    new, count = re.subn(rf"\btcp dport {old_port}\b",
                         "tcp dport { " + ", ".join(map(str, targets)) + " }", saved)
    if not count:
        raise fw.FwError("Не найден прежний порт портала в подтверждённых правилах сети")
    fw.run([fw.NFT, "-c", "-f", "-"], stdin=new)
    backup.mkdir(parents=True, exist_ok=True)
    snapshot = {"live": fw.snapshot(), "keep": saved, "state": state}
    path = backup / "web-firewall.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    path.chmod(0o600)
    try:
        fw.load_text(new)
        from nodus.tls_service import _write

        _write(fw.keep_file(), new, 0o600)
    except Exception:
        fw._restore(snapshot["live"])
        raise
