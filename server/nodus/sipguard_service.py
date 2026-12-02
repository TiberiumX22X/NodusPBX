"""Защита SIP от подбора паролей.

Asterisk присылает события безопасности по AMI (право `security`): неверный пароль, неизвестная
учётная запись. Служба считает неудачи по адресам в скользящем окне; при превышении порога адрес
блокируется: он попадает в таблицу sip_bans и в файл ACL pjsip_bans.conf, после чего Asterisk
перечитывает ACL без разрыва действующих звонков. Адреса локальных сетей станции, loopback и
белый список не блокируются никогда. Режимы: block (блокировать), watch (только событие), off.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nodus import clock, events_service, hints_service
from nodus.ami import Ami, AmiError
from nodus.models import SipBan
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.sipguard")
FAIL_EVENTS = {"ChallengeResponseFailed", "InvalidPassword", "InvalidAccountID"}
Net = ipaddress.IPv4Network | ipaddress.IPv6Network


def acl_path() -> str:
    return os.environ.get("NODUS_ACL_FILE", "/etc/asterisk/pjsip_bans.conf")


def parse_remote(raw: str) -> str | None:
    """«IPV4/UDP/1.2.3.4/5060» → «1.2.3.4»; для чужого формата — None."""
    parts = raw.split("/")
    cand = parts[2] if len(parts) >= 4 else raw
    try:
        return str(ipaddress.ip_address(cand.strip()))
    except ValueError:
        return None


def _nets(values: list[str]) -> list[Net]:
    out: list[Net] = []
    for v in values:
        try:
            out.append(ipaddress.ip_network(v.strip(), strict=False))
        except ValueError:
            continue
    return out


def _in(addr: ipaddress.IPv4Address | ipaddress.IPv6Address, nets: list[Net]) -> bool:
    return any(addr in n for n in nets if n.version == addr.version)


def trust(db: Session, ip: str) -> str | None:
    """Почему адрес не блокируется: loopback, whitelist (белый список), local (сеть станции)."""
    addr = ipaddress.ip_address(ip)
    if addr.is_loopback:
        return "loopback"
    if _in(addr, _nets(list(get_setting(db, "sipguard.whitelist")))):
        return "whitelist"
    if _in(addr, _nets(list(get_setting(db, "network.local_nets")))):
        return "local"
    return None


def protected(db: Session, ip: str) -> bool:
    return trust(db, ip) is not None


class Counter:
    """Неудачи по адресам в скользящем окне."""

    MAX_ADDRESSES = 20000  # при сканировании с множества адресов словарь не растёт дальше

    def __init__(self) -> None:
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def add(self, ip: str, window: int, now: float | None = None) -> int:
        t = time.monotonic() if now is None else now
        if ip not in self.hits and len(self.hits) >= self.MAX_ADDRESSES:
            self.prune(window, t)
            if len(self.hits) >= self.MAX_ADDRESSES:  # всё ещё полно: забываем самые старые
                for old in sorted(self.hits, key=lambda k: self.hits[k][-1])[: len(self.hits) // 2]:
                    del self.hits[old]
        q = self.hits[ip]
        q.append(t)
        while q and q[0] < t - window:
            q.popleft()
        return len(q)

    def prune(self, window: int, now: float | None = None) -> int:
        """Убрать адреса, у которых не осталось неудач в окне. Возвращает число убранных."""
        t = time.monotonic() if now is None else now
        dead = [k for k, q in self.hits.items() if not q or q[-1] < t - window]
        for k in dead:
            del self.hits[k]
        return len(dead)

    def forget(self, ip: str) -> None:
        self.hits.pop(ip, None)


def active_bans(db: Session) -> list[SipBan]:
    now = clock.utcnow()
    return list(db.scalars(
        select(SipBan).where((SipBan.until.is_(None)) | (SipBan.until > now)).order_by(SipBan.id)
    ))  # fmt: skip


def ban(db: Session, ip: str, *, source: str, reason: str, minutes: int | None = None,
        failures: int = 0, account: str | None = None) -> SipBan | None:  # fmt: skip
    """Заблокировать адрес. None — адрес защищён или уже заблокирован."""
    if protected(db, ip):
        return None
    now = clock.utcnow()
    row = db.scalar(select(SipBan).where(SipBan.ip == ip))
    if row is not None and (row.until is None or row.until > now):
        return None
    if minutes is None:
        minutes = int(get_setting(db, "sipguard.ban_minutes"))
    until = now + timedelta(minutes=minutes) if minutes > 0 else None
    if row is None:
        row = SipBan(ip=ip)
        db.add(row)
    row.reason, row.source, row.failures, row.last_account = reason[:500], source, failures, account
    row.created_at, row.until = now, until
    db.flush()
    return row


def unban(db: Session, ban_id: int) -> str | None:
    row = db.get(SipBan, ban_id)
    if row is None:
        return None
    ip = row.ip
    db.delete(row)
    events_service.resolve(db, "sip_ban", ip)
    return ip


def expire(db: Session) -> int:
    now = clock.utcnow()
    old = list(db.scalars(select(SipBan).where(SipBan.until.is_not(None), SipBan.until <= now)))
    for b in old:
        events_service.resolve(db, "sip_ban", b.ip)
    db.execute(delete(SipBan).where(SipBan.until.is_not(None), SipBan.until <= now))
    return len(old)


def acl_text(db: Session) -> str:
    lines = ["; Заблокированные адреса: файл ведёт портал NodusPBX (Антифрод → Защита SIP)"]
    ips = [b.ip for b in active_bans(db)]
    if ips:
        lines.append("[nodus-bans]\ntype=acl")
        lines += [f"deny={ip}/{'128' if ':' in ip else '32'}" for ip in ips]
    return "\n".join(lines) + "\n"


def write_acl(db: Session, path: str | None = None) -> bool:
    """Записать файл ACL, если он изменился. True — файл обновлён."""
    path = path or acl_path()
    text = acl_text(db)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except FileNotFoundError:
        pass
    # запись на месте: файл принадлежит службе, а каталог /etc/asterisk — нет (временный файл
    # и переименование там невозможны)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def local_failures(db: Session, counter: Counter, ip: str, msg: dict[str, str]) -> bool:
    """Неудачные регистрации с адреса из сети станции: события «Внимание» без блокировки.

    Телефон в своей сети с неверным номером или паролем (например, остался настроен на старую
    станцию) шлёт запросы непрерывно и забивает журнал; станция его не блокирует (это свой
    аппарат), но администратор должен о нём узнать. Порог и окно те же, что у блокировки."""
    window = int(get_setting(db, "sipguard.window_seconds"))
    n = counter.add(f"local:{ip}", window)
    if n < int(get_setting(db, "sipguard.max_failures")):
        return False
    counter.forget(f"local:{ip}")
    account = (msg.get("AccountID") or "")[:128] or None
    what = "неверный пароль" if msg.get("Event") != "InvalidAccountID" else "такого номера нет"
    events_service.emit(db, "sipguard", "sip_local_failures",
                        f"Устройство {ip} из сети станции шлёт неудачные регистрации "
                        f"(номер {account or '—'}: {what}); станция его не блокирует, проверьте "
                        "настройки телефона", level="warning", dedupe_key=ip,
                        details={"ip": ip, "failures": n, "account": account})  # fmt: skip
    return True


def on_failure(db: Session, counter: Counter, msg: dict[str, str]) -> SipBan | None:
    """Одно событие безопасности; возвращает блокировку, если порог превышен."""
    mode = str(get_setting(db, "sipguard.mode"))
    if mode == "off" or msg.get("Event") not in FAIL_EVENTS:
        return None
    ip = parse_remote(msg.get("RemoteAddress", ""))
    if ip is None:
        return None
    why = trust(db, ip)
    if why == "local":
        local_failures(db, counter, ip, msg)  # из сети станции не блокируем, но сообщаем
    if why is not None:
        return None
    window = int(get_setting(db, "sipguard.window_seconds"))
    n = counter.add(ip, window)
    if n < int(get_setting(db, "sipguard.max_failures")):
        return None
    account = (msg.get("AccountID") or "")[:128] or None
    counter.forget(ip)
    reason = f"подбор пароля SIP: {n} неудачных входов за {window} с"
    if mode == "watch":
        events_service.emit(db, "sipguard", "sip_bruteforce",
                            f"Подбор пароля SIP с адреса {ip} ({n} попыток, учётная запись "
                            f"{account or '—'}); блокировка выключена", level="warning",
                            dedupe_key=ip, details={"ip": ip, "failures": n})  # fmt: skip
        return None
    row = ban(db, ip, source="auto", reason=reason, failures=n, account=account)
    if row is not None:
        minutes = int(get_setting(db, "sipguard.ban_minutes"))
        tail = f"на {minutes} мин" if minutes else "навсегда"
        events_service.emit(db, "sipguard", "sip_ban",
                            f"Заблокирован адрес {ip} {tail}: {reason}", level="warning",
                            dedupe_key=ip, details={"ip": ip, "failures": n,
                                                    "account": account},
                            recovery_managed=True)  # fmt: skip
    return row


_applied: dict[str, str] = {}  # файл ACL → текст, который Asterisk уже перечитал


async def apply_acl(engine: Any, ami: Ami) -> None:
    """Записать файл ACL и, если он отличается от перечитанного Asterisk, перечитать его.

    Файл может быть записан и порталом (ручная блокировка, снятие), поэтому сравниваем с тем,
    что Asterisk уже получил, а не с результатом записи. Модуль res_pjsip_acl перечитывания не
    поддерживает: ACL подхватывает res_pjsip."""

    def work() -> str:
        with Session(engine) as db:
            write_acl(db)
            db.commit()
        with open(acl_path(), encoding="utf-8") as f:
            return f.read()

    text = await asyncio.to_thread(work)
    if _applied.get(acl_path()) != text:
        await ami.command("module reload res_pjsip.so")
        _applied[acl_path()] = text


async def watch(engine: Any, factory: Callable[[], Ami] | None = None, pause: float = 15.0) -> None:
    """Слушать события безопасности Asterisk; при потере AMI переподключаться."""
    if factory is None:
        from nodus.dispatch_service import ami_factory as factory  # noqa: PLC0415
    counter = Counter()
    while True:
        queue: asyncio.Queue[dict[str, str]] = asyncio.Queue(maxsize=5000)
        ami = factory()

        def push(m: dict[str, str], q: asyncio.Queue[dict[str, str]] = queue) -> None:
            if m.get("Event") in FAIL_EVENTS and not q.full():
                q.put_nowait(m)

        ami.on_event = push
        try:
            await ami.connect()
            _applied.clear()  # Asterisk мог перезапуститься: перечитать ACL заново
            hints_service.forget()
            await apply_acl(engine, ami)
            await hints_service.apply_hints(engine, ami)
            log.info("Защита SIP: связь с AMI установлена, ACL и подсказки применены")
            last_expire = time.monotonic()
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=10)
                except TimeoutError:
                    msg = None
                    if ami.closed:
                        raise AmiError("Соединение с AMI потеряно") from None
                    await ami.action("Ping", timeout=10)  # полуоткрытое соединение выдаст ошибку
                if ami.closed:
                    raise AmiError("Соединение с AMI потеряно")

                def work(m: dict[str, str] | None = msg) -> bool:
                    with Session(engine) as db:
                        changed = False
                        if m is not None:
                            changed = on_failure(db, counter, m) is not None
                        db.commit()
                        return changed

                await asyncio.to_thread(work)
                await apply_acl(engine, ami)  # и блокировки, внесённые порталом
                await hints_service.apply_hints(engine, ami)  # и подсказки BLF
                if time.monotonic() - last_expire > 60:
                    last_expire = time.monotonic()

                    def purge() -> None:
                        with Session(engine) as db:
                            expire(db)
                            counter.prune(int(get_setting(db, "sipguard.window_seconds")))
                            db.commit()

                    await asyncio.to_thread(purge)
        except AmiError as exc:
            log.warning("Защита SIP: %s; переподключение через %s с", exc, pause)
        except Exception:
            log.exception("Защита SIP: нет связи с AMI, повтор через %s с", pause)
        finally:
            try:
                await ami.close()
            except Exception:  # noqa: BLE001, S110
                pass
        await asyncio.sleep(pause)
