"""Отправка событий по каналам: e-mail (почтовый сервер сети) и webhook.

Интернета на узлах нет, поэтому внешних мессенджеров здесь нет: только то, что доступно в сети
станции. Проверка и отправка идут в службе AGI (она работает на главном узле).
"""

from __future__ import annotations

import json
import logging
import smtplib
import ssl
import urllib.request
from collections.abc import Callable
from datetime import timedelta
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.events_service import RANK
from nodus.models import Event, NotificationChannel
from nodus.security import decrypt
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.notify")
MAX_ATTEMPTS = 5
FRESH = timedelta(hours=24)  # включённый позже канал не засыпает старыми событиями

Sender = Callable[[NotificationChannel, dict[str, Any], str | None], None]


class ChannelError(ValueError):
    pass


def validate_config(kind: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Привести настройки канала к допустимому виду или вызвать ChannelError."""
    if kind == "webhook":
        url = str(cfg.get("url", "")).strip()
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ChannelError("Адрес webhook: http:// или https://, с именем сервера")
        return {"url": url}
    if kind == "email":
        host = str(cfg.get("host", "")).strip()
        to = [x.strip() for x in cfg.get("to", []) if str(x).strip()]
        if not host or not to or not cfg.get("from"):
            raise ChannelError(
                "Для почты нужны сервер, адрес отправителя и хотя бы один получатель"
            )
        if any("@" not in x or "\n" in x or "\r" in x for x in [*to, str(cfg["from"])]):
            raise ChannelError("Неверный адрес электронной почты")
        port = int(cfg.get("port") or 25)
        security = cfg.get("security", "none")
        if security not in ("none", "starttls", "ssl") or not 1 <= port <= 65535:
            raise ChannelError("Защита соединения: none, starttls или ssl; порт 1–65535")
        return {"host": host, "port": port, "security": security, "from": str(cfg["from"]),
                "to": to, "username": str(cfg.get("username", "")).strip()}  # fmt: skip
    raise ChannelError("Неизвестный тип канала")


def _subject(db_station: str, ev: dict[str, Any]) -> str:
    mark = {"error": "ОШИБКА", "warning": "Внимание", "info": "Сведения"}.get(ev["level"], "")
    return f"[NodusPBX {db_station}] {mark}: {ev['title']}"[:200].replace("\n", " ")


def _text(ev: dict[str, Any]) -> str:
    lines = [ev["title"], "", f"Уровень: {ev['level']}", f"Источник: {ev['source']}",
             f"Код: {ev['code']}", f"Время: {ev['at']}", f"Повторов: {ev['count']}"]  # fmt: skip
    if ev.get("node"):
        lines.append(f"Узел: {ev['node']}")
    if ev.get("details"):
        lines += ["", json.dumps(ev["details"], ensure_ascii=False, indent=1)]
    return "\n".join(lines)


def send_email(ch: NotificationChannel, ev: dict[str, Any], station: str | None) -> None:
    c = ch.config
    msg = EmailMessage()
    msg["Subject"] = _subject(station or "", ev)
    msg["From"], msg["To"] = c["from"], ", ".join(c["to"])
    msg.set_content(_text(ev))
    pw = decrypt(ch.secret_encrypted) if ch.secret_encrypted else None
    ctx = ssl.create_default_context()
    if c["security"] == "ssl":
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(c["host"], c["port"], timeout=15, context=ctx)
    else:
        smtp = smtplib.SMTP(c["host"], c["port"], timeout=15)
    with smtp:
        if c["security"] == "starttls":
            smtp.starttls(context=ctx)
        if c.get("username"):
            smtp.login(c["username"], pw or "")
        smtp.send_message(msg)


def send_webhook(ch: NotificationChannel, ev: dict[str, Any], station: str | None) -> None:
    body = json.dumps({"station": station, "event": ev}, ensure_ascii=False).encode()
    req = urllib.request.Request(ch.config["url"], data=body, method="POST")  # noqa: S310
    req.add_header("Content-Type", "application/json; charset=utf-8")
    if ch.secret_encrypted:
        req.add_header("Authorization", "Bearer " + decrypt(ch.secret_encrypted))
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310
        if r.status >= 300:
            raise OSError(f"ответ {r.status}")


SENDERS: dict[str, Sender] = {"email": send_email, "webhook": send_webhook}


def event_dict(e: Event) -> dict[str, Any]:
    return {
        "id": e.id,
        "at": e.at.isoformat(),
        "level": e.level,
        "source": e.source,
        "code": e.code,
        "title": e.title,
        "details": e.details,
        "node": e.node,
        "count": e.count,
    }


def send_test(
    db: Session, ch: NotificationChannel, senders: dict[str, Sender] | None = None
) -> None:
    station = str(get_setting(db, "station.name"))
    ev = {"id": 0, "at": clock.utcnow().isoformat(), "level": "info", "source": "test",
          "code": "test", "title": "Проверка канала уведомлений", "details": {}, "node": None,
          "count": 1}  # fmt: skip
    (senders or SENDERS)[ch.kind](ch, ev, station)


def dispatch(db: Session, senders: dict[str, Sender] | None = None) -> dict[str, int]:
    """Разослать новые события. Событие считается отправленным, когда его приняли все каналы,
    которым оно подходит по уровню; сбойный канал повторяется до MAX_ATTEMPTS раз."""
    senders = senders or SENDERS
    channels = db.scalars(
        select(NotificationChannel).where(NotificationChannel.enabled.is_(True))
    ).all()
    if not channels:
        return {"sent": 0, "failed": 0}
    station = str(get_setting(db, "station.name"))
    now = clock.utcnow()
    pending = db.scalars(
        select(Event).where(Event.notified_at.is_(None), Event.resolved_at.is_(None),
                            Event.acknowledged_at.is_(None), Event.notify_attempts < MAX_ATTEMPTS,
                            Event.at > now - FRESH).order_by(Event.id).limit(50)
    ).all()  # fmt: skip
    sent = failed = 0
    for ev in pending:
        ok = True
        for ch in channels:
            if RANK[ev.level] < RANK[ch.min_level]:
                continue
            try:
                senders[ch.kind](ch, event_dict(ev), station)
                ch.last_ok_at, ch.last_error = now, None
                sent += 1
            except Exception as e:  # noqa: BLE001
                ok = False
                failed += 1
                ch.last_error = f"{type(e).__name__}: {e}"[:300]
                log.warning("Канал %s: %s", ch.name, ch.last_error)
        if ok:
            ev.notified_at = now
        else:
            ev.notify_attempts += 1
    db.commit()
    return {"sent": sent, "failed": failed}


__all__ = ["ChannelError", "dispatch", "send_test", "validate_config"]
