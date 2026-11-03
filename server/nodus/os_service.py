"""Состояние ОС для портала (чтение без root) и подготовка заданий помощнику."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from nodus import apply_service as ap

HOSTNAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


def _run(args: list[str]) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=5, check=False)  # noqa: S603
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _json(args: list[str]) -> Any:
    try:
        return json.loads(_run(args) or "null")
    except ValueError:
        return None


def interfaces() -> list[dict[str, Any]]:
    out = []
    for it in _json(["ip", "-j", "addr"]) or []:
        if it.get("ifname") == "lo":
            continue
        v4 = [{"address": a["local"], "prefix": a["prefixlen"]}
              for a in it.get("addr_info", []) if a.get("family") == "inet"]  # fmt: skip
        out.append({"name": it.get("ifname"), "mac": it.get("address"),
                    "state": it.get("operstate"), "addresses": v4})  # fmt: skip
    return out


def gateway() -> dict[str, str] | None:
    for r in _json(["ip", "-j", "route", "show", "default"]) or []:
        if r.get("gateway"):
            return {"address": r["gateway"], "interface": r.get("dev", "")}
    return None


def dns_servers() -> list[str]:
    res: list[str] = []
    for f in ("/run/systemd/resolve/resolv.conf", "/etc/resolv.conf"):
        try:
            text = Path(f).read_text()
        except OSError:
            continue
        found = re.findall(r"^nameserver\s+(\S+)", text, re.M)
        res = [x for x in found if not x.startswith("127.")]
        if res:
            break
    return res


def timedate() -> dict[str, Any]:
    kv = dict(ln.split("=", 1) for ln in _run(["timedatectl", "show"]).splitlines() if "=" in ln)
    return {
        "known": bool(kv),
        "timezone": kv.get("Timezone", ""),
        "synchronized": kv.get("NTPSynchronized") == "yes",
        "ntp_enabled": kv.get("NTP") == "yes",
    }


def clock_offset() -> float | None:
    """Расхождение часов с эталоном, секунд (по модулю); None — служба времени не отвечает."""
    text = _run(["chronyc", "tracking"])
    m = re.search(r"^System time\s*:\s*([\d.]+) seconds", text, re.M)
    if m:
        return float(m.group(1))
    status = _run(["timedatectl", "timesync-status"])
    m = re.search(r"Offset:\s*([+-]?[\d.]+)\s*(us|ms|s)\b", status)
    if m:
        return abs(float(m.group(1))) * {"us": 1e-6, "ms": 1e-3, "s": 1.0}[m.group(2)]
    return None


def ntp_servers() -> list[str]:
    found: list[str] = []
    for f in sorted(Path("/etc/systemd/timesyncd.conf.d").glob("*.conf")) + [
        Path("/etc/systemd/timesyncd.conf")
    ]:
        try:
            m = re.findall(r"^NTP=(.*)$", f.read_text(), re.M)
        except OSError:
            continue
        if m:
            found = m[-1].split()
    if not found:
        for f in sorted(Path("/etc/chrony/sources.d").glob("*.sources")):
            try:
                found += re.findall(r"^server\s+(\S+)", f.read_text(), re.M)
            except OSError:
                pass
    return found


def netchange() -> dict[str, Any] | None:
    f = Path(os.environ.get("NODUS_APPLY_STATE", "/var/lib/nodus-apply-state/status.json"))
    try:
        st = json.loads((f.parent / "netchange.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(st, dict):
        return None
    if st.get("state") == "pending":
        st["seconds_left"] = max(0, int(st.get("deadline", 0)) - int(time.time()))
    return st


def snapshot() -> dict[str, Any]:
    return {
        "hostname": _run(["hostname"]).strip(),
        "interfaces": interfaces(),
        "gateway": gateway(),
        "dns": dns_servers(),
        "time": timedate(),
        "ntp_servers": ntp_servers(),
        "change": netchange(),
        "helper": ap.helper_installed(),
        "job": ap.job(),
    }


def write_params(params: dict[str, Any]) -> None:
    """Параметры для помощника: файл только для root и служебного пользователя (0600)."""
    d = ap.files_dir()
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "os.json.tmp"
    tmp.write_text(json.dumps(params), encoding="utf-8")
    tmp.chmod(0o600)
    tmp.replace(d / "os.json")
