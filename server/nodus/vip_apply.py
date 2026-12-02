"""Одиночный общий IPv4: root-helper, постоянная настройка и подтверждаемый откат.

Не меняет основной адрес/шлюз и не запускает HA. Файл состояния пишет только root.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from nodus import os_apply as oa

CONF_PATH = os.environ.get("NODUS_HA_CONF", "/etc/nodus/ha.conf")

TIMER = "nodus-vip-rollback"


def state_path() -> Path:
    return oa.STATE_DIR / "vip.json"


def read_state() -> dict[str, Any]:
    try:
        d = json.loads(state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(d: dict[str, Any]) -> None:
    oa.STATE_DIR.mkdir(parents=True, exist_ok=True)
    p = state_path().with_suffix(".tmp")
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    p.chmod(0o644)
    p.replace(state_path())


def validate(d: dict[str, Any]) -> dict[str, Any]:
    iface = str(d.get("interface", ""))
    if not oa.IFACE.fullmatch(iface) or iface == "lo" or ":" in iface:
        raise oa.OsError("Выберите сетевой интерфейс узла (не loopback и не псевдоним)")
    try:
        addr = ipaddress.IPv4Address(d.get("address", ""))
        prefix = int(d.get("prefix", 0))
        net = ipaddress.IPv4Network(f"{addr}/{prefix}", strict=False)
    except (ValueError, TypeError) as e:
        raise oa.OsError("Укажите IPv4-адрес и маску от 8 до 30 бит") from e
    if (not 8 <= prefix <= 30 or addr.is_loopback or addr.is_multicast
            or addr.is_unspecified or addr.is_link_local or addr.is_reserved
            or addr in (net.network_address, net.broadcast_address)):
        raise oa.OsError("Недопустимый общий IPv4-адрес или маска")
    return {"interface": iface, "address": str(addr), "prefix": prefix}


def guarded() -> None:
    if Path(CONF_PATH).exists():
        raise oa.OsError("Настроена HA-пара: общий адрес управляется в разделе «Узлы»")
    if (oa.read_state() or {}).get("state") == "pending":
        raise oa.OsError("Сначала подтвердите или отмените изменение основной сети")


def inventory() -> list[dict[str, Any]]:
    try:
        d = json.loads(oa.run(["ip", "-j", "-4", "address", "show"]).stdout)
    except ValueError as e:
        raise oa.OsError("Не удалось прочитать адреса интерфейсов") from e
    if not isinstance(d, list):
        raise oa.OsError("Не удалось прочитать адреса интерфейсов")
    return d


def check_interface(c: dict[str, Any], check_address: bool = False) -> None:
    items = inventory()
    iface = next((i for i in items if i.get("ifname") == c["interface"]), None)
    if iface is None:
        raise oa.OsError("Сетевого интерфейса нет")
    if check_address:
        if "UP" not in iface.get("flags", []):
            raise oa.OsError("Интерфейс выключен: сначала подключите его к сети телефонов")
        if any(a.get("local") == c["address"] for i in items for a in i.get("addr_info", [])):
            raise oa.OsError("Адрес уже назначен этому серверу; "
                             "существующий адрес не захватывается")


def probe(c: dict[str, Any]) -> None:
    # Не пропускаем проверку при отсутствии утилиты или неизвестной реализации arping.
    if not shutil.which("arping"):
        raise oa.OsError("Для проверки конфликта установите iputils-arping и повторите включение")
    version = oa.run(["arping", "-V"], check=False)
    if "iputils" not in (version.stdout + version.stderr).lower():
        raise oa.OsError("Нужен arping из iputils для проверки занятого адреса")
    r = oa.run(["arping", "-D", "-I", c["interface"], "-c", "3", "-w", "5",
                c["address"]], check=False)
    if r.returncode != 0:
        raise oa.OsError("Общий IP занят или проверка ARP не удалась. "
                         "Освободите его на всех узлах SSO")


def cidr(c: dict[str, Any]) -> str:
    return f"{c['address']}/{c['prefix']}"


def prepare(c: dict[str, Any]) -> dict[str, Any]:
    """Определить постоянную настройку до изменения файлов/адресов."""
    backend = oa.detect_backend(c["interface"])
    a = dict(c, backend=backend)
    if backend == "networkmanager":
        uuid = oa.run(["nmcli", "-g", "GENERAL.CON-UUID", "device", "show",
                       c["interface"]]).stdout.strip()
        if not re.fullmatch(r"[a-fA-F0-9-]{36}", uuid):
            raise oa.OsError("Не найден профиль NetworkManager для интерфейса")
        existing = oa.run(["nmcli", "-g", "ipv4.addresses", "connection", "show",
                           "uuid", uuid]).stdout
        if c["address"] in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", existing):
            raise oa.OsError("Адрес уже записан в профиле NetworkManager")
        a["uuid"] = uuid
    elif backend == "networkd":
        out = oa.run(["env", "LC_ALL=C", "networkctl", "--no-pager", "status",
                      c["interface"]]).stdout
        m = re.search(r"Network File:\s+(/\S+\.network)\s", out + "\n")
        if not m or not re.fullmatch(r"[A-Za-z0-9_.-]+\.network", Path(m[1]).name):
            raise oa.OsError("Не найден действующий .network-файл интерфейса")
        a["file"] = f"etc/systemd/network/{Path(m[1]).name}.d/90-nodus-vip.conf"
    else:
        if len(c["interface"] + ":nv") > 15:
            raise oa.OsError("Для ifupdown имя интерфейса вместе с :nv "
                             "должно быть не длиннее 15 знаков")
        if any(x.get("label") == c["interface"] + ":nv"
               for i in inventory() for x in i.get("addr_info", [])):
            raise oa.OsError("Псевдоним интерфейса :nv уже используется")
        a["file"] = "etc/network/nodus-vip"
    if a.get("file") and oa._p(a["file"]).exists():
        raise oa.OsError("Файл общего адреса уже существует; проверьте прежнюю настройку")
    return a


def persist(a: dict[str, Any], enable: bool) -> None:
    backend, iface = a["backend"], a["interface"]
    if backend == "networkmanager":
        oa.run(["nmcli", "connection", "modify", "uuid", a["uuid"],
                "+ipv4.addresses" if enable else "-ipv4.addresses", cidr(a)])
        return
    f = oa._p(a["file"])
    if enable:
        f.parent.mkdir(parents=True, exist_ok=True)
        if backend == "networkd":
            text = f"# Nodus: одиночный общий IP\n[Network]\nAddress={cidr(a)}\n"
        else:
            text = (f"# Nodus: одиночный общий IP\nauto {iface}:nv\n"
                    f"iface {iface}:nv inet static\n    address {cidr(a)}\n")
        f.write_text(text, encoding="utf-8")
        f.chmod(0o644)
    else:
        f.unlink(missing_ok=True)
    if backend == "ifupdown":
        main = oa._p("etc/network/interfaces")
        # Явное включение работает и без исходного source interfaces.d/*.
        line = "source /etc/network/nodus-vip"
        text = main.read_text(encoding="utf-8")
        text = "\n".join(s for s in text.splitlines() if s.strip() != line) + "\n"
        if enable:
            text += line + "\n"
        main.write_text(text, encoding="utf-8")
    if backend == "networkd":
        # Применение адреса ниже через ip, без reconfigure основного интерфейса.
        oa.run(["networkctl", "reload"])


def remove(a: dict[str, Any], permanent: bool = True) -> None:
    if permanent:
        persist(a, False)
    items = inventory()
    if any(i.get("ifname") == a["interface"] and any(
            x.get("local") == a["address"] for x in i.get("addr_info", [])) for i in items):
        oa.run(["ip", "address", "del", cidr(a), "dev", a["interface"]])


def add(a: dict[str, Any], permanent: bool = True) -> None:
    if permanent:
        persist(a, True)
    oa.run(["ip", "address", "add", cidr(a), "dev", a["interface"]])
    # GARP меняет соседские записи; его ошибка тоже приводит к откату операции.
    oa.run(["arping", "-U", "-I", a["interface"], "-c", "3", a["address"]])


def save(raw: dict[str, Any]) -> str:
    guarded()
    st = read_state()
    if st.get("active") or (st.get("change") or {}).get("state") == "pending":
        raise oa.OsError("Сначала выключите общий IP и подтвердите изменение")
    c = validate(raw)
    check_interface(c)
    st["draft"] = c
    write_state(st)
    return "Параметры сохранены. Адрес не назначен; SSO может продолжать им пользоваться"


def change(enable: bool, wait: int = 120) -> str:
    guarded()
    st = read_state()
    if (st.get("change") or {}).get("state") == "pending":
        raise oa.OsError("Подтвердите или отмените предыдущее изменение общего IP")
    if not oa.MIN_WAIT <= wait <= oa.MAX_WAIT:
        raise oa.OsError("Неверное время подтверждения")
    previous = st.get("active")
    if enable:
        if previous:
            raise oa.OsError("Общий IP уже включён")
        c = validate(st.get("draft") or {})
        check_interface(c, check_address=True)
        probe(c)
        target = prepare(c)
    else:
        if not previous:
            raise oa.OsError("Общий IP уже выключен")
        target = None
    st["change"] = {"state": "pending", "previous": previous, "target": target,
                    "deadline": int(time.time()) + wait}
    write_state(st)  # до первой мутации: boot guard сможет вернуть прежнее состояние
    try:
        oa.run(["systemctl", "stop", f"{TIMER}.timer"], check=False)
        oa.run(["systemctl", "reset-failed", f"{TIMER}.service"], check=False)
        oa.run(["systemd-run", f"--unit={TIMER}", f"--on-active={wait}s", "--collect",
                f"--setenv=PYTHONPATH={Path(__file__).resolve().parents[1]}",
                sys.executable, "-m", "nodus.vip_apply", "revert", "--auto"])
        if previous:
            remove(previous, permanent=False)
        if target:
            add(target, permanent=False)
        st["active"] = target
        write_state(st)
    except Exception:
        revert(auto=True)
        raise
    return f"Общий IP {'включён' if enable else 'выключен'}. Подтвердите за {wait} с, иначе откат"


def confirm() -> str:
    st = read_state()
    ch = st.get("change") or {}
    if ch.get("state") != "pending":
        raise oa.OsError("Нет изменения общего IP для подтверждения")
    if int(ch["deadline"]) <= int(time.time()):
        revert(auto=True)
        raise oa.OsError("Время подтверждения истекло, изменение отменено")
    if ch.get("target"):
        a = ch["target"]
        present = any(i.get("ifname") == a["interface"] and any(
            x.get("local") == a["address"] and x.get("prefixlen") == a["prefix"]
            for x in i.get("addr_info", [])) for i in inventory())
        if not present:
            raise oa.OsError("Общий IP отсутствует на интерфейсе: подтвердить включение нельзя")
        persist(ch["target"], True)
    if ch.get("previous"):
        persist(ch["previous"], False)
    ch["state"] = "confirmed"
    write_state(st)
    oa.run(["systemctl", "stop", f"{TIMER}.timer"], check=False)
    return "Изменение общего IP подтверждено"


def revert(auto: bool = False) -> str:
    st = read_state()
    ch = st.get("change") or {}
    if ch.get("state") != "pending":
        if auto:
            return "Откат общего IP не нужен"
        raise oa.OsError("Нет изменения общего IP для отката")
    oa.run(["systemctl", "stop", f"{TIMER}.timer"], check=False)
    if ch.get("target"):
        remove(ch["target"])
    if ch.get("previous"):
        a = ch["previous"]
        present = any(i.get("ifname") == a["interface"] and any(
            x.get("local") == a["address"] for x in i.get("addr_info", []))
            for i in inventory())
        if present:
            persist(a, True)
        else:
            check_interface(a, check_address=True)
            probe(a)
            add(a)
    st["active"] = ch.get("previous")
    ch["state"] = "rolled_back"
    write_state(st)
    return "Прежнее состояние общего IP восстановлено"


def main(argv: list[str]) -> int:
    try:
        # Общая блокировка для root-helper, таймера и загрузочного guard.
        import fcntl

        oa.STATE_DIR.mkdir(parents=True, exist_ok=True)
        with (oa.STATE_DIR / "vip.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            cmd = argv[0] if argv else ""
            if cmd in ("save", "activate", "deactivate"):
                raw = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise oa.OsError("Параметры общего IP должны быть объектом")
                if cmd == "save":
                    msg = save(raw)
                else:
                    if raw.get("confirm") is not True:
                        raise oa.OsError("Требуется подтверждение операции")
                    msg = change(cmd == "activate", int(raw.get("wait", 120)))
            elif cmd == "confirm":
                msg = confirm()
            elif cmd in ("revert", "guard"):
                msg = revert(auto=cmd == "guard" or "--auto" in argv)
            elif cmd == "ha-check":
                st = read_state()
                if st.get("active") or (st.get("change") or {}).get("state") == "pending":
                    raise oa.OsError("Сначала выключите одиночный общий IP и подтвердите изменение")
                msg = "Одиночный общий IP выключен"
            else:
                raise oa.OsError("Неизвестная команда общего IP")
        print(msg)
        return 0
    except (oa.OsError, OSError, ValueError, TypeError, KeyError, IndexError) as e:
        st = read_state()
        if (st.get("change") or {}).get("state") == "pending":
            st["change"]["error"] = str(e)[:300]
            try:
                write_state(st)
            except OSError:
                pass
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
