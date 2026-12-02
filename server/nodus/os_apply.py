"""Системные настройки ОС от root: сеть (IP, шлюз, DNS) с автооткатом, имя хоста, пояс, NTP.

Запускает помощник (deploy/root-helper.sh): python -m nodus.os_apply network|system|confirm|...
revert|guard.
Сетевое изменение: резервная копия файлов -> новые настройки -> перезапуск сети -> таймер отката.
Если за срок не придёт подтверждение «Всё работает» (из портала по новому адресу), таймер вернёт
файлы и перезапустит сеть. Если сервер перезагрузили до подтверждения, откат делает служба guard.
Параметры — не доверенный JSON: всё проверяется здесь заново.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zoneinfo
from pathlib import Path
from typing import Any

IFACE = re.compile(r"[A-Za-z0-9_.:-]{1,15}")
HOSTNAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
NTP_HOST = re.compile(r"[A-Za-z0-9.-]{1,253}")
TIMER_UNIT = "nodus-net-rollback"
MIN_WAIT, MAX_WAIT = 30, 900
KEEP_BACKUPS = 3

ROOT = Path(os.environ.get("NODUS_OS_ROOT", "/"))
STATE_DIR = Path(os.environ.get("NODUS_OS_STATE", "/var/lib/nodus-apply-state"))
BACKUP_DIR = Path(os.environ.get("NODUS_OS_BACKUP", "/var/lib/nodus-net-backup"))
ENV_FILE = Path(os.environ.get("NODUS_ENV_FILE", "/etc/nodus/nodus.env"))


class OsError(Exception):
    pass


def run(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603
    if check and r.returncode != 0:
        raise OsError(f"{' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:200]}")
    return r


def _p(rel: str) -> Path:
    return ROOT / rel.lstrip("/")


# ---- проверка параметров ---------------------------------------------------------------------


def validate_network(d: dict[str, Any]) -> dict[str, Any]:
    iface = str(d.get("interface", ""))
    if not IFACE.fullmatch(iface) or iface == "lo":
        raise OsError("Неверное имя интерфейса")
    try:
        addr = ipaddress.IPv4Address(str(d.get("address", "")))
        prefix = int(d.get("prefix", 0))
        net = ipaddress.IPv4Network(f"{addr}/{prefix}", strict=False)
        gw = ipaddress.IPv4Address(str(d.get("gateway", "")))
    except (ValueError, TypeError) as e:
        raise OsError(f"Неверный адрес, маска или шлюз: {e}") from e
    if not 8 <= prefix <= 30:
        raise OsError("Маска: от 8 до 30 бит")
    if gw not in net or gw == addr or addr in (net.network_address, net.broadcast_address):
        raise OsError("Шлюз должен быть в той же сети, что и адрес, и отличаться от него")
    if addr.is_loopback or addr.is_multicast or addr.is_unspecified:
        raise OsError("Недопустимый адрес")
    dns: list[str] = []
    for x in d.get("dns") or []:
        try:
            dns.append(str(ipaddress.IPv4Address(str(x))))
        except ValueError as e:
            raise OsError(f"DNS: не адрес «{x}»") from e
    if len(dns) > 3:
        raise OsError("DNS: не больше трёх серверов")
    wait = int(d.get("wait", 120))
    if not MIN_WAIT <= wait <= MAX_WAIT:
        raise OsError(f"Время на подтверждение: от {MIN_WAIT} до {MAX_WAIT} секунд")
    return {"interface": iface, "address": str(addr), "prefix": prefix, "gateway": str(gw),
            "dns": dns, "wait": wait}  # fmt: skip


# ---- определение способа настройки сети --------------------------------------------------------


def _active(unit: str) -> bool:
    return run(["systemctl", "is-active", "--quiet", unit], check=False).returncode == 0


def detect_backend(iface: str) -> str:
    """networkmanager | networkd | ifupdown; иначе OsError."""
    if _active("NetworkManager.service"):
        r = run(["nmcli", "-g", "GENERAL.STATE", "device", "show", iface], check=False)
        if r.returncode == 0 and r.stdout.strip() and "unmanaged" not in r.stdout:
            return "networkmanager"
    cfg = _p("etc/network/interfaces")
    texts = [cfg.read_text(errors="replace")] if cfg.is_file() else []
    d = _p("etc/network/interfaces.d")
    if d.is_dir():
        texts += [f.read_text(errors="replace") for f in sorted(d.iterdir()) if f.is_file()]
    if any(re.search(rf"^\s*iface\s+{re.escape(iface)}\s+inet\b", t, re.M) for t in texts):
        return "ifupdown"
    if _active("systemd-networkd.service"):
        return "networkd"
    raise OsError("Не удалось определить, чем настроена сеть (поддерживаются ifupdown, "
                  "systemd-networkd, NetworkManager)")  # fmt: skip


# ---- резервная копия и откат файлов ----------------------------------------------------------

TOUCHED = ("etc/network/interfaces", "etc/network/interfaces.d", "etc/resolv.conf",
           "etc/systemd/network", "etc/systemd/resolved.conf.d",
           "etc/NetworkManager/system-connections")  # fmt: skip


def _state_file() -> Path:
    return STATE_DIR / "netchange.json"


def read_state() -> dict[str, Any] | None:
    try:
        return json.loads(_state_file().read_text())
    except (OSError, ValueError):
        return None


def write_state(**fields: Any) -> dict[str, Any]:
    st = (read_state() or {}) | fields
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = _state_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.chmod(0o644)
    tmp.replace(_state_file())
    return st


def make_backup() -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = BACKUP_DIR / stamp
    dest.mkdir(parents=True, exist_ok=True)
    BACKUP_DIR.chmod(0o700)
    present: list[str] = []
    for rel in (*TOUCHED, "etc/hostname"):
        src = _p(rel)
        if src.exists() or src.is_symlink():
            present.append(rel)
            target = dest / "files" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir() and not src.is_symlink():
                shutil.copytree(src, target, symlinks=True)
            elif src.is_symlink():
                os.symlink(os.readlink(src), target)
            else:
                shutil.copy2(src, target)
    if ENV_FILE.is_file():
        shutil.copy2(ENV_FILE, dest / "nodus.env")
    (dest / "present.json").write_text(json.dumps(present))
    for old in sorted(p for p in BACKUP_DIR.iterdir() if p.is_dir())[:-KEEP_BACKUPS]:
        shutil.rmtree(old, ignore_errors=True)
    return dest


def restore_backup(dest: Path) -> None:
    present = set(json.loads((dest / "present.json").read_text()))
    for rel in TOUCHED:
        cur = _p(rel)
        if cur.is_dir() and not cur.is_symlink():
            shutil.rmtree(cur)
        elif cur.exists() or cur.is_symlink():
            cur.unlink()
        if rel in present:
            src = dest / "files" / rel
            cur.parent.mkdir(parents=True, exist_ok=True)
            if src.is_symlink():
                os.symlink(os.readlink(src), cur)
            elif src.is_dir():
                shutil.copytree(src, cur, symlinks=True)
            else:
                shutil.copy2(src, cur)
    if (dest / "nodus.env").is_file():
        shutil.copy2(dest / "nodus.env", ENV_FILE)


# ---- запись настроек --------------------------------------------------------------------------

_STANZA_START = re.compile(r"^\s*(auto|allow-\S+|iface|source\S*|mapping|no-\S+)\b")


def strip_iface(text: str, iface: str) -> str:
    """Убрать из interfaces строки auto/allow-hotplug и блок iface для интерфейса."""
    out: list[str] = []
    skipping = False
    for line in text.splitlines():
        m = re.match(r"^\s*(auto|allow-\S+)\s+(.*)$", line)
        if m:
            names = m.group(2).split()
            if iface in names:
                names = [n for n in names if n != iface]
                if names:
                    out.append(f"{m.group(1)} {' '.join(names)}")
                continue
        if re.match(rf"^\s*iface\s+{re.escape(iface)}\s+inet\b", line):
            skipping = True
            continue
        if skipping:
            if _STANZA_START.match(line):
                skipping = False
            elif line.strip() == "" or line[:1] in (" ", "\t", "#"):
                continue
            else:
                skipping = False
        out.append(line)
    return "\n".join(out).rstrip() + "\n"


def render_ifupdown_stanza(n: dict[str, Any]) -> str:
    return (f"\nauto {n['interface']}\niface {n['interface']} inet static\n"
            f"    address {n['address']}/{n['prefix']}\n    gateway {n['gateway']}\n")  # fmt: skip


def render_networkd(n: dict[str, Any]) -> str:
    dns = "".join(f"DNS={x}\n" for x in n["dns"])
    return (f"[Match]\nName={n['interface']}\n\n[Network]\nAddress={n['address']}/{n['prefix']}\n"
            f"Gateway={n['gateway']}\n{dns}")  # fmt: skip


def _write_dns(dns: list[str]) -> None:
    resolv = _p("etc/resolv.conf")
    if resolv.is_symlink():  # systemd-resolved: свой файл настроек
        d = _p("etc/systemd/resolved.conf.d")
        d.mkdir(parents=True, exist_ok=True)
        (d / "nodus.conf").write_text("[Resolve]\nDNS=" + " ".join(dns) + "\n")
        return
    keep = []
    if resolv.is_file():
        keep = [ln for ln in resolv.read_text().splitlines()
                if ln.split()[:1] in (["search"], ["domain"], ["options"])]  # fmt: skip
    resolv.write_text(
        "".join(f"nameserver {x}\n" for x in dns) + "\n".join(keep) + ("\n" if keep else "")
    )


def _apply_files(n: dict[str, Any], backend: str) -> None:
    iface = n["interface"]
    if backend == "ifupdown":
        cfg = _p("etc/network/interfaces")
        files = [cfg] if cfg.is_file() else []
        d = _p("etc/network/interfaces.d")
        if d.is_dir():
            files += [f for f in sorted(d.iterdir()) if f.is_file()]
        for f in files:
            f.write_text(strip_iface(f.read_text(errors="replace"), iface))
        cfg.parent.mkdir(parents=True, exist_ok=True)
        with cfg.open("a") as fh:
            fh.write(render_ifupdown_stanza(n))
        if n["dns"]:
            _write_dns(n["dns"])
    elif backend == "networkd":
        d = _p("etc/systemd/network")
        d.mkdir(parents=True, exist_ok=True)
        (d / f"05-nodus-{iface}.network").write_text(render_networkd(n))


def _reload(n: dict[str, Any], backend: str) -> None:
    iface = n["interface"]
    if backend == "ifupdown":
        # демон DHCP, поднятый при загрузке по «inet dhcp», сам не останавливается: без этого после
        # смены на статику адресом продолжает управлять DHCP (аренда, «dynamic» в ip addr)
        run(["dhcpcd", "-k", iface], check=False)
        run(["systemctl", "restart", "networking.service"])
        if n["dns"] and not _p("etc/resolv.conf").is_symlink():
            _write_dns(n["dns"])  # dhcpcd при остановке стирает nameserver: пишем заново
        if n["dns"] and _p("etc/resolv.conf").is_symlink():
            run(["systemctl", "restart", "systemd-resolved.service"], check=False)
    elif backend == "networkd":
        run(["networkctl", "reload"])
        run(["networkctl", "reconfigure", iface], check=False)
        run(["systemctl", "restart", "systemd-resolved.service"], check=False)
    elif backend == "networkmanager":
        name = run(["nmcli", "-g", "GENERAL.CONNECTION", "device", "show", iface]).stdout.strip()
        if not name:
            raise OsError("Для интерфейса нет подключения NetworkManager")
        args = ["nmcli", "connection", "modify", name, "ipv4.method", "manual",
                "ipv4.addresses", f"{n['address']}/{n['prefix']}", "ipv4.gateway", n["gateway"],
                "ipv4.dns", " ".join(n["dns"])]  # fmt: skip
        run(args)
        run(["nmcli", "connection", "up", name])


def _reload_after_restore(st: dict[str, Any]) -> None:
    backend, iface = st.get("backend"), st.get("interface", "")
    if backend == "ifupdown":
        run(["systemctl", "restart", "networking.service"], check=False)
        run(["systemctl", "restart", "systemd-resolved.service"], check=False)
    elif backend == "networkd":
        run(["networkctl", "reload"], check=False)
        run(["networkctl", "reconfigure", iface], check=False)
    elif backend == "networkmanager":
        run(["nmcli", "connection", "reload"], check=False)
        name = run(["nmcli", "-g", "GENERAL.CONNECTION", "device", "show", iface], check=False)
        if name.stdout.strip():
            run(["nmcli", "connection", "up", name.stdout.strip()], check=False)


def _host_in_env(old: str, new: str) -> bool:
    """Если портал слушает старый адрес — переписать на новый (строка NODUS_HOST)."""
    if not ENV_FILE.is_file():
        return False
    lines = ENV_FILE.read_text().splitlines()
    changed = False
    for i, ln in enumerate(lines):
        if ln.strip() == f"NODUS_HOST={old}":
            lines[i] = f"NODUS_HOST={new}"
            changed = True
    if changed:
        ENV_FILE.write_text("\n".join(lines) + "\n")
    return changed


def current_address(iface: str) -> str:
    r = run(["ip", "-j", "-4", "addr", "show", "dev", iface], check=False)
    try:
        for itf in json.loads(r.stdout):
            for a in itf.get("addr_info", []):
                return str(a["local"])
    except (ValueError, KeyError):
        pass
    return ""


# ---- действия -----------------------------------------------------------------------------------


def address_in_use(iface: str, addr: str) -> bool:
    """Проверка занятости адреса по ARP (arping из iputils); без неё проверка пропускается."""
    if not shutil.which("arping"):
        return False
    v = run(["arping", "-V"], check=False)
    if "iputils" not in (v.stdout + v.stderr):
        return False
    r = run(["arping", "-D", "-c", "2", "-w", "3", "-I", iface, addr], check=False)
    return r.returncode == 1


def apply_network(raw: dict[str, Any]) -> str:
    from nodus import vip_apply

    vip_state = vip_apply.read_state()
    if vip_state.get("active") or (vip_state.get("change") or {}).get("state") == "pending":
        raise OsError("Сначала выключите общий IP и подтвердите изменение")
    st = read_state()
    if st and st.get("state") == "pending":
        raise OsError("Предыдущее изменение сети ещё не подтверждено")
    n = validate_network(raw)
    backend = detect_backend(n["interface"])
    old = current_address(n["interface"])
    if n["address"] != old and address_in_use(n["interface"], n["address"]):
        raise OsError(f"Адрес {n['address']} уже занят другим устройством в сети")
    backup = make_backup()
    deadline = int(time.time()) + n["wait"]
    write_state(state="pending", backend=backend, interface=n["interface"], new=n, old_address=old,
                backup=str(backup), deadline=deadline, at=int(time.time()), message="")  # fmt: skip
    try:
        _apply_files(n, backend)
        env_changed = bool(old) and _host_in_env(old, n["address"])
        # таймер отката ставится ДО перезапуска сети: при обрыве связи откат всё равно сработает
        # служба прошлого таймера, если упала, остаётся загруженной и мешает создать новую
        run(
            ["systemctl", "reset-failed", f"{TIMER_UNIT}.service", f"{TIMER_UNIT}.timer"],
            check=False,
        )
        run(["systemd-run", f"--unit={TIMER_UNIT}", f"--on-active={n['wait']}s",
             f"--setenv=NODUS_ENV_FILE={ENV_FILE}",
             "--description=NodusPBX: откат сети без подтверждения",
             sys.executable, "-m", "nodus.os_apply", "revert", "--auto"])  # fmt: skip
        _reload(n, backend)
        if env_changed:
            run(["systemctl", "restart", "nodus.service"], check=False)
    except Exception as e:
        run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
        restore_backup(backup)
        _reload_after_restore(read_state() or {})
        write_state(state="failed", message=str(e)[:300])
        raise OsError(f"Не удалось применить, прежние настройки возвращены: {e}") from e
    return f"Применено. Подтвердите в течение {n['wait']} с, иначе сеть вернётся"


def confirm() -> str:
    st = read_state()
    if not st or st.get("state") != "pending":
        raise OsError("Нет изменения сети, ожидающего подтверждения")
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    write_state(state="confirmed", message="Подтверждено", confirmed_at=int(time.time()))
    return "Изменение сети подтверждено"


def revert(auto: bool = False) -> str:
    st = read_state()
    if not st or st.get("state") != "pending":
        if auto:
            return "Откат не нужен"
        raise OsError("Нет изменения сети для отката")
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    restore_backup(Path(st["backup"]))
    _reload_after_restore(st)
    if st.get("old_address"):
        run(["systemctl", "restart", "nodus.service"], check=False)
    write_state(state="rolled_back", message="Подтверждения не было, настройки возвращены"
                if auto else "Возвращено вручную", rolled_back_at=int(time.time()))  # fmt: skip
    return "Прежние настройки сети возвращены"


def guard() -> str:
    """При запуске сервера: неподтверждённое изменение откатывается (таймер не дожил)."""
    st = read_state()
    if st and st.get("state") == "pending":
        return revert(auto=True)
    return "Ничего не ожидает подтверждения"


def system_settings(raw: dict[str, Any]) -> str:
    done: list[str] = []
    if raw.get("timezone"):
        tz = str(raw["timezone"])
        if tz not in zoneinfo.available_timezones():
            raise OsError("Неизвестный часовой пояс")
        run(["timedatectl", "set-timezone", tz])
        done.append("часовой пояс")
    if raw.get("hostname"):
        h = str(raw["hostname"])
        if not HOSTNAME.fullmatch(h):
            raise OsError("Имя хоста: строчные латиница и цифры, дефис внутри, до 63 знаков")
        run(["hostnamectl", "set-hostname", h])
        hosts = _p("etc/hosts")
        if hosts.is_file():
            lines = hosts.read_text().splitlines()
            lines = [f"127.0.1.1\t{h}" if ln.startswith("127.0.1.1") else ln for ln in lines]
            if not any(ln.startswith("127.0.1.1") for ln in lines):
                lines.append(f"127.0.1.1\t{h}")
            hosts.write_text("\n".join(lines) + "\n")
        done.append("имя хоста")
    if "ntp_servers" in raw:
        servers = [str(s) for s in (raw.get("ntp_servers") or [])]
        if len(servers) > 4 or not all(NTP_HOST.fullmatch(s) for s in servers):
            raise OsError("NTP: до четырёх серверов (имя или адрес)")
        _set_ntp(servers)
        done.append("серверы времени")
    if not done:
        raise OsError("Нечего менять")
    return "Применено: " + ", ".join(done)


def _set_ntp(servers: list[str]) -> None:
    if _active("chrony.service") or _active("chronyd.service"):
        d = _p("etc/chrony/sources.d")
        d.mkdir(parents=True, exist_ok=True)
        f = d / "nodus.sources"
        if servers:
            f.write_text("".join(f"server {s} iburst\n" for s in servers))
        else:
            f.unlink(missing_ok=True)
        run(["chronyc", "reload", "sources"], check=False)
        return
    d = _p("etc/systemd/timesyncd.conf.d")
    d.mkdir(parents=True, exist_ok=True)
    f = d / "nodus.conf"
    if servers:
        f.write_text("[Time]\nNTP=" + " ".join(servers) + "\n")
    else:
        f.unlink(missing_ok=True)
    run(["timedatectl", "set-ntp", "true"], check=False)
    run(["systemctl", "restart", "systemd-timesyncd.service"], check=False)


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    try:
        if cmd in ("network", "system"):
            raw = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise OsError("Файл параметров не объект")
            msg = apply_network(raw) if cmd == "network" else system_settings(raw)
        elif cmd == "confirm":
            msg = confirm()
        elif cmd == "revert":
            msg = revert(auto="--auto" in argv)
        elif cmd == "guard":
            msg = guard()
        else:
            raise OsError("Неизвестная команда")
    except (OsError, OSError, ValueError, IndexError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
