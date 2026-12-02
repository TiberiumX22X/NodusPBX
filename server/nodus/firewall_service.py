"""Сетевая защита станции (nftables): сети, правила для служб, подсказки сетей, расчёт правил.

Портал ничего не применяет сам: он считает правила и кладёт их помощнику с правами root
(`fw-apply`), который проверяет текст, загружает его с автооткатом по таймеру и ждёт
подтверждения из портала. Правила живут в отдельной таблице `inet nodus_fw`; чужие таблицы
не затрагиваются. Входящий трафик закрыт, кроме перечисленного; исходящий не ограничивается.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import apply_service as ap
from nodus import os_service
from nodus.models import Device, FirewallNet, Node, Setting, Trunk
from nodus.settings_store import get_setting

MODES = ("all", "nets", "closed")
SERVICE_TITLES = {
    "portal": "Портал, API и диспетчер",
    "provisioning": "HTTP-автонастройка телефонов",
    "ssh": "SSH (вход на сервер)",
    "sip": "SIP (регистрация телефонов и линий)",
    "rtp": "RTP (голос)",
}
NAME_RE = re.compile(r"[^\x00-\x1f<>\"']{1,64}")
NFT_BIN = "/usr/sbin/nft"


class FwError(Exception):
    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


# ---- сети ----


def parse_net(raw: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
    try:
        net = ipaddress.ip_network(raw.strip(), strict=False)
    except ValueError as e:
        raise FwError("Сеть записана неверно, пример: 192.168.5.0/24 или 203.0.113.7") from e
    if net.prefixlen == 0:
        raise FwError("Сеть 0.0.0.0/0 — это «все»: выберите режим «Всем» у службы")
    if net.version == 4 and net.prefixlen < 8:
        raise FwError("Слишком широкая сеть: префикс не меньше /8")
    if net.version == 6 and net.prefixlen < 16:
        raise FwError("Слишком широкая сеть: префикс не меньше /16")
    return net


def nets(db: Session) -> list[FirewallNet]:
    return list(db.scalars(select(FirewallNet).order_by(FirewallNet.name)))


def add_net(db: Session, name: str, cidr: str) -> FirewallNet:
    name = name.strip()
    if not NAME_RE.fullmatch(name):
        raise FwError("Название: от 1 до 64 знаков без кавычек и угловых скобок")
    net = parse_net(cidr)
    text = str(net)
    if db.scalar(select(FirewallNet.id).where(FirewallNet.name == name)):
        raise FwError("Сеть с таким названием уже есть")
    if db.scalar(select(FirewallNet.id).where(FirewallNet.cidr == text)):
        raise FwError("Такая сеть уже есть в списке")
    row = FirewallNet(name=name, cidr=text)
    db.add(row)
    db.flush()
    return row


def remove_net(db: Session, net_id: int) -> str:
    row = db.get(FirewallNet, net_id)
    if row is None:
        raise FwError("Сеть не найдена", 404)
    services = get_services(db)
    for s in services.values():
        s["nets"] = [i for i in s["nets"] if i != net_id]
    set_services(db, services)
    name = row.name
    db.delete(row)
    db.flush()
    return name


# ---- службы ----


def _int(db: Session, key: str, default: int) -> int:
    try:
        return int(get_setting(db, key))
    except (TypeError, ValueError):
        return default


def portal_port() -> int:
    try:
        return int(os.environ.get("NODUS_PORT", "8000"))
    except ValueError:
        return 8000


def catalog(db: Session) -> dict[str, list[tuple[str, str]]]:
    """Службы и их порты: (протокол, порт или диапазон)."""
    sip = [("udp", str(_int(db, "sip.udp_port", 5060)))]
    if _int(db, "sip.tcp_port", 5060) > 0:
        sip.append(("tcp", str(_int(db, "sip.tcp_port", 5060))))
    if _int(db, "sip.tls_port", 5061) > 0:
        sip.append(("tcp", str(_int(db, "sip.tls_port", 5061))))
    return {
        "portal": [("tcp", str(_int(db, "portal.port", portal_port())))],
        "provisioning": [("tcp", str(_int(db, "provisioning.http_port", 8000)))],
        "ssh": [("tcp", str(_int(db, "firewall.ssh_port", 22)))],
        "sip": sip,
        "rtp": [
            ("udp", f"{_int(db, 'network.rtp_start', 10000)}-{_int(db, 'network.rtp_end', 20000)}")
        ],
    }


def get_services(db: Session) -> dict[str, dict[str, Any]]:
    raw = get_setting(db, "firewall.services") or {}
    out: dict[str, dict[str, Any]] = {}
    for key in SERVICE_TITLES:
        v = raw.get(key) if isinstance(raw, dict) else None
        v = v if isinstance(v, dict) else {}
        mode = v.get("mode") if v.get("mode") in MODES else "nets"
        ids = [int(i) for i in v.get("nets", []) if isinstance(i, int)]
        out[key] = {"mode": mode, "nets": ids}
    return out


def set_services(db: Session, services: dict[str, dict[str, Any]]) -> None:
    row = db.scalar(select(Setting).where(Setting.key == "firewall.services"))
    if row is not None:
        row.value = {k: {"mode": v["mode"], "nets": sorted(set(v["nets"]))}
                     for k, v in services.items()}  # fmt: skip


def validate_services(db: Session, raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    known = {n.id for n in nets(db)}
    out: dict[str, dict[str, Any]] = {}
    for key in SERVICE_TITLES:
        v = raw.get(key)
        if not isinstance(v, dict):
            raise FwError(f"Нет настроек службы {key}")
        mode = v.get("mode")
        if mode not in MODES:
            raise FwError("Режим службы: all, nets или closed")
        ids = v.get("nets", [])
        if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
            raise FwError("Список сетей записан неверно")
        if any(i not in known for i in ids):
            raise FwError("Выбрана сеть, которой нет в списке")
        out[key] = {"mode": mode, "nets": ids}
    return out


# ---- подсказки сетей ----


def _slash24(ip: str) -> ipaddress.IPv4Network | None:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if a.version != 4 or a.is_loopback or a.is_unspecified:
        return None
    return ipaddress.ip_network(f"{a}/24", strict=False)  # type: ignore[return-value]


def _covered(cidr: str, existing: list[ipaddress.IPv4Network | ipaddress.IPv6Network]) -> bool:
    net = ipaddress.ip_network(cidr, strict=False)
    return any(net.version == e.version and net.subnet_of(e) for e in existing)  # type: ignore[arg-type]


def suggestions(db: Session, admin_ip: str | None) -> list[dict[str, str]]:
    """Сети, которые станция видит вокруг себя; уже добавленные и покрытые не показываются."""
    have = [ipaddress.ip_network(n.cidr, strict=False) for n in nets(db)]
    found: dict[str, dict[str, str]] = {}

    def offer(cidr: str, name: str, source: str) -> None:
        if cidr in found or _covered(cidr, have):
            return
        found[cidr] = {"cidr": cidr, "name": name[:64], "source": source}

    if admin_ip:
        try:
            a = ipaddress.ip_address(admin_ip)
            if not a.is_loopback:
                offer(str(ipaddress.ip_network(a)), "Ваш компьютер", "Ваш адрес в портале")
        except ValueError:
            pass
    for it in os_service.interfaces():
        for a in it["addresses"]:
            net = ipaddress.ip_interface(f"{a['address']}/{a['prefix']}").network
            if net.is_link_local or net.prefixlen < 8:
                continue
            offer(str(net), f"Сеть станции ({it['name']})", f"Интерфейс {it['name']}")
    n_dev: dict[str, int] = {}
    for ip in db.scalars(select(Device.last_ip).where(Device.last_ip.is_not(None))):
        net24 = _slash24(str(ip))
        if net24:
            n_dev[str(net24)] = n_dev.get(str(net24), 0) + 1
    for cidr, count in n_dev.items():
        offer(cidr, f"Телефоны {cidr}", f"Телефоны, обращавшиеся к станции: {count}")
    for t in db.scalars(select(Trunk).where(Trunk.is_deleted.is_(False))):
        try:
            ipaddress.ip_address(t.host)
        except ValueError:
            continue  # по имени адрес не определяем: его вводят вручную
        offer(str(ipaddress.ip_network(t.host)), f"Линия {t.name}", f"Транк {t.name}")
    for n in db.scalars(select(Node)):
        try:
            ipaddress.ip_address(n.address)
        except ValueError:
            continue
        offer(str(ipaddress.ip_network(n.address)), f"Узел {n.name}", f"Узел кластера {n.name}")
    for cidr in get_setting(db, "provisioning.allowed_networks") or []:
        try:
            offer(str(parse_net(str(cidr))), f"Настройка телефонов {cidr}",
                  "Сеть, которой разрешена выдача настроек телефонам")  # fmt: skip
        except FwError:
            continue
    for cidr in get_setting(db, "network.local_nets") or []:
        try:
            offer(str(parse_net(str(cidr))), f"Локальная сеть {cidr}",
                  "Локальная сеть из настроек сети станции")  # fmt: skip
        except FwError:
            continue
    return list(found.values())


def auto_setup(db: Session, admin_ip: str | None) -> dict[str, Any]:
    """Одной кнопкой: добавить сети станции и открыть службы только им (безопасный вариант)."""
    added: list[str] = []
    for s in suggestions(db, admin_ip):
        if s["source"].startswith("Интерфейс") or s["source"].startswith("Ваш адрес"):
            try:
                add_net(db, s["name"], s["cidr"])
                added.append(s["cidr"])
            except FwError:
                continue
    ids = [n.id for n in nets(db)]
    set_services(db, {k: {"mode": "nets", "nets": ids} for k in SERVICE_TITLES})
    return {"added": added, "nets": len(ids)}


# ---- расчёт правил ----


def _ports(rules: list[tuple[str, str]], proto: str) -> str | None:
    ports = [p for pr, p in rules if pr == proto]
    if not ports:
        return None
    return ports[0] if len(ports) == 1 else "{ " + ", ".join(ports) + " }"


def _addr_sets(cidrs: list[str]) -> tuple[list[str], list[str]]:
    v4 = [c for c in cidrs if ":" not in c]
    v6 = [c for c in cidrs if ":" in c]
    return v4, v6


def _allow_lines(rules: list[tuple[str, str]], cidrs: list[str] | None) -> list[str]:
    """Правила разрешения; cidrs=None — всем."""
    lines: list[str] = []
    for proto in ("tcp", "udp"):
        ports = _ports(rules, proto)
        if not ports:
            continue
        if cidrs is None:
            lines.append(f"{proto} dport {ports} accept")
            continue
        v4, v6 = _addr_sets(cidrs)
        if v4:
            lines.append(f"ip saddr {{ {', '.join(v4)} }} {proto} dport {ports} accept")
        if v6:
            lines.append(f"ip6 saddr {{ {', '.join(v6)} }} {proto} dport {ports} accept")
    return lines


def compute(db: Session, admin_ip: str | None) -> dict[str, Any]:
    """Правила, их понятное описание, предупреждения и ошибки (блокирующие применение)."""
    by_id = {n.id: n for n in nets(db)}
    services = get_services(db)
    cat = catalog(db)
    errors: list[str] = []
    warnings: list[str] = []
    summary: list[dict[str, Any]] = []
    body: list[str] = []
    flood: list[str] = []
    ssh_rate = _int(db, "firewall.ssh_per_minute", 10)
    portal_rate = _int(db, "firewall.portal_per_minute", 120)
    ban = max(1, _int(db, "firewall.ban_minutes", 10))
    meters = {"portal": portal_rate, "ssh": ssh_rate}

    for key, cfg in services.items():
        rules = cat[key]
        cidrs = None if cfg["mode"] == "all" else [by_id[i].cidr for i in cfg["nets"] if i in by_id]
        names = [by_id[i].name for i in cfg["nets"] if i in by_id]
        title = SERVICE_TITLES[key]
        ports_text = ", ".join(f"{p.upper()} {n}" for p, n in rules)
        if cfg["mode"] == "all":
            who = "все"
            if key in ("portal", "ssh"):
                warnings.append(f"{title.split(' (')[0]} открыт всем адресам")
        elif cfg["mode"] == "closed" or not cidrs:
            who = "никто"
            if cfg["mode"] == "nets":
                warnings.append(f"{title.split(' (')[0]}: сети не выбраны, служба закрыта для всех")
        else:
            who = ", ".join(names)
        summary.append({"service": key, "title": title, "ports": ports_text,
                        "mode": cfg["mode"], "who": who})  # fmt: skip
        if cfg["mode"] != "closed" and (cfg["mode"] == "all" or cidrs):
            body += _allow_lines(rules, cidrs)
        if key in meters and meters[key] > 0 and cfg["mode"] != "closed":
            tcp = _ports(rules, "tcp")
            flood.append(
                f"tcp dport {tcp} ct state new ip saddr @ban4 drop\n"
                f"    tcp dport {tcp} ct state new meter fl_{key} {{ ip saddr limit rate over "
                f"{meters[key]}/minute burst {meters[key]} packets }} "
                f"add @ban4 {{ ip saddr timeout {ban}m }} drop"
            )

    admin_ok = True
    p_cfg = services["portal"]
    if p_cfg["mode"] != "all" and admin_ip:
        try:
            a = ipaddress.ip_address(admin_ip)
        except ValueError:
            a = None
        if a is not None and not a.is_loopback:
            allowed = [ipaddress.ip_network(by_id[i].cidr) for i in p_cfg["nets"] if i in by_id]
            admin_ok = any(a.version == n.version and a in n for n in allowed)
    if not admin_ok:
        errors.append(
            f"Ваш адрес {admin_ip} не входит в сети, которым открыт портал: после применения "
            "вы потеряете доступ. Добавьте свою сеть и выберите её для портала"
        )
    if p_cfg["mode"] == "closed":
        errors.append("Портал нельзя закрыть для всех: управлять станцией будет невозможно")

    node_addrs: list[str] = []
    for n in db.scalars(select(Node)):
        try:
            node_addrs.append(str(ipaddress.ip_address(n.address)))
        except ValueError:
            continue
    v4n = [a for a in node_addrs if ":" not in a]
    lines = [
        "set ban4 { type ipv4_addr; flags dynamic,timeout; timeout 10m; }",
        "chain input {",
        "    type filter hook input priority 0; policy drop;",
        '    iifname "lo" accept',
        "    ct state invalid drop",
        "    ct state established,related accept",
        "    ip6 nexthdr icmpv6 accept",
        "    icmp type { destination-unreachable, time-exceeded, parameter-problem } accept",
        "    udp sport 67 udp dport 68 accept",
    ]
    if get_setting(db, "firewall.icmp"):
        lines.append("    icmp type echo-request limit rate 10/second accept")
    if v4n:
        lines.append(f"    ip saddr {{ {', '.join(v4n)} }} accept")  # узлы кластера: всё
    lines += [f"    {x}" for x in flood]
    lines += [f"    {x}" for x in body]
    lines.append("}")
    return {"ruleset": "\n".join(lines), "summary": summary, "errors": errors,
            "warnings": warnings, "admin_ok": admin_ok,
            "cluster": v4n}  # fmt: skip


# ---- состояние помощника ----


def state_file() -> Path:
    return ap.state_file().with_name("firewall.json")


def helper_state() -> dict[str, Any]:
    try:
        st = json.loads(state_file().read_text())
    except (OSError, ValueError):
        return {"state": "none"}
    if not isinstance(st, dict):
        return {"state": "none"}
    if st.get("state") == "pending":
        st["seconds_left"] = max(0, int(st.get("deadline", 0)) - int(time.time()))
    return st


def nft_present() -> bool:
    return os.path.exists(NFT_BIN)


def write_params(ruleset: str, wait: int) -> None:
    d = ap.files_dir()
    d.mkdir(parents=True, exist_ok=True)
    for name, data in (("fw.nft", ruleset), ("fw.json", json.dumps({"wait": wait}))):
        tmp = d / f"{name}.tmp"
        tmp.write_text(data, encoding="utf-8")
        tmp.chmod(0o600)
        tmp.replace(d / name)
