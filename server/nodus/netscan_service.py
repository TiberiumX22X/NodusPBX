"""Поиск телефонов в локальной сети: проверка адресов подсети, отпечаток по веб-странице и MAC.

Только частные подсети и не больше 2046 адресов. Станция и телефоны стоят в одной VLAN, поэтому
MAC берётся из ARP-таблицы станции; за маршрутизатором MAC недоступен, и такой аппарат в реестр
автоматически не добавить.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

MAX_HOSTS = 2046
CONNECT_TIMEOUT = 0.4
HTTP_TIMEOUT = 1.5
WORKERS = 64

# Первые три байта MAC (OUI) известных производителей: подсказка, если страница аппарата закрыта.
OUI = {
    "000b82": "Grandstream", "c074ad": "Grandstream", "ec74d7": "Grandstream",
    "001565": "Yealink", "805ec0": "Yealink", "805e0c": "Yealink", "249ad8": "Yealink",
    "0c383e": "Fanvil",
}  # fmt: skip
VENDORS = (
    ("Grandstream", re.compile(r"grandstream", re.I),
     re.compile(r"\b((?:GXP|GRP|GXV|GHP|DP|HT|WP|GWN)\s?-?\d{3,4}\w?)\b")),
    ("Yealink", re.compile(r"yealink", re.I), re.compile(r"\b(SIP-?T\d{2}\w*|T\d{2}[A-Z]?)\b")),
    ("Fanvil", re.compile(r"fanvil", re.I), re.compile(r"\b(X\d{1,2}\w{0,3}|H\d)\b")),
)  # fmt: skip

ARP_FILE = "/proc/net/arp"


class ScanError(ValueError):
    pass


def parse_cidr(raw: str) -> ipaddress.IPv4Network:
    try:
        net = ipaddress.ip_network((raw or "").strip(), strict=False)
    except ValueError as e:
        raise ScanError("Подсеть в виде 192.168.1.0/24") from e
    if net.version != 4:
        raise ScanError("Поддерживается только IPv4")
    if not (net.is_private or net.is_link_local) or net.is_loopback:
        raise ScanError("Сканируются только частные подсети (10.x, 172.16–31.x, 192.168.x)")
    if net.num_addresses - 2 > MAX_HOSTS:
        raise ScanError("Подсеть слишком большая: не шире /21 (до 2046 адресов)")
    return net  # type: ignore[return-value]


def fingerprint(text: str) -> tuple[str, str]:
    """(производитель, модель) по заголовкам и странице; пустые строки, если не опознан."""
    for vendor, word, model_re in VENDORS:
        if word.search(text):
            m = model_re.search(text)
            return vendor, (m.group(1).replace(" ", "").upper() if m else "")
    return "", ""


def http_probe(ip: str) -> dict[str, Any] | None:
    """Порт 80, затем 443: живой ли веб-интерфейс и что на нём написано. None — порты закрыты."""
    for port, tls in ((80, False), (443, True)):
        try:
            sock = socket.create_connection((ip, port), timeout=CONNECT_TIMEOUT)
        except OSError:
            continue
        sock.close()
        try:
            if tls:
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE  # у телефонов самоподписанные сертификаты
                conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                    ip, port, timeout=HTTP_TIMEOUT, context=ctx
                )
            else:
                conn = http.client.HTTPConnection(ip, port, timeout=HTTP_TIMEOUT)
            conn.request("GET", "/", headers={"User-Agent": "NodusPBX-scan"})
            r = conn.getresponse()
            head = " ".join(f"{k}: {v}" for k, v in r.getheaders())
            body = r.read(16384).decode("utf-8", "replace")
            conn.close()
            return {"port": port, "text": head + "\n" + body, "server": r.getheader("Server") or ""}
        except (OSError, http.client.HTTPException):
            return {"port": port, "text": "", "server": ""}
    return None


def read_arp(path: str = ARP_FILE) -> dict[str, str]:
    """ip → mac (12 знаков) для завершённых записей ARP."""
    out: dict[str, str] = {}
    try:
        lines = Path(path).read_text().splitlines()[1:]
    except OSError:
        return out
    for ln in lines:
        p = ln.split()
        if len(p) >= 4 and p[2] == "0x2" and re.fullmatch(r"([0-9a-f]{2}:){5}[0-9a-f]{2}", p[3]):
            mac = p[3].replace(":", "")
            if mac != "000000000000":
                out[p[0]] = mac
    return out


def _ping(ip: str) -> None:
    """Запрос на 80-й порт заставляет ядро выяснить MAC по ARP, даже если порт закрыт."""
    try:
        socket.create_connection((ip, 80), timeout=CONNECT_TIMEOUT).close()
    except OSError:
        pass


class Job:
    def __init__(self, cidr: str, total: int) -> None:
        self.cidr = cidr
        self.total = total
        self.done = 0
        self.state = "running"  # running | done | error
        self.error = ""
        self.hits: list[dict[str, Any]] = []
        self.lock = threading.Lock()


_current: Job | None = None
_guard = threading.Lock()


def start(
    cidr: str,
    *,
    probe: Callable[[str], dict[str, Any] | None] | None = None,
    arp: Callable[[], dict[str, str]] | None = None,
    ping: Callable[[str], None] | None = None,
    wait: bool = False,
) -> Job:
    global _current  # noqa: PLW0603
    probe, arp, ping = probe or http_probe, arp or read_arp, ping or _ping
    net = parse_cidr(cidr)
    hosts = [str(h) for h in net.hosts()]
    with _guard:
        if _current is not None and _current.state == "running":
            raise ScanError("Поиск уже идёт: дождитесь окончания")
        job = _current = Job(str(net), len(hosts))

    def one(ip: str) -> None:
        ping(ip)
        res = probe(ip)
        with job.lock:
            job.done += 1
            if res is not None:
                job.hits.append({"ip": ip, **res})

    def run() -> None:
        try:
            with ThreadPoolExecutor(WORKERS) as pool:
                list(pool.map(one, hosts))
            table = arp()
            have = {h["ip"] for h in job.hits}
            with job.lock:
                for ip in table:
                    if ip not in have and ipaddress.ip_address(ip) in net:
                        job.hits.append({"ip": ip, "port": 0, "text": "", "server": ""})
                for h in job.hits:
                    h["mac"] = table.get(h["ip"])
            job.state = "done"
        except Exception as e:  # noqa: BLE001 - любая ошибка должна дойти до экрана
            job.state, job.error = "error", str(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    if wait:
        t.join()
    return job


def current() -> Job | None:
    return _current


def reset() -> None:
    global _current  # noqa: PLW0603
    _current = None


def describe(job: Job) -> list[dict[str, Any]]:
    """Находки как строки таблицы: производитель, модель, MAC; без привязки к базе."""
    rows = []
    with job.lock:
        hits = list(job.hits)
    for h in sorted(hits, key=lambda x: ipaddress.ip_address(x["ip"])):
        vendor, model = fingerprint(h.get("text", ""))
        mac = h.get("mac")
        by_oui = OUI.get(mac[:6], "") if mac else ""
        rows.append(
            {
                "ip": h["ip"],
                "mac": mac,
                "vendor": vendor or by_oui,
                "model": model,
                "is_phone": bool(vendor or by_oui),
                "web": bool(h.get("port")),
                "server": (h.get("server") or "")[:80],
            }
        )
    return rows
