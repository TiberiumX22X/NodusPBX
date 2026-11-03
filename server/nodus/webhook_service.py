"""Webhook событий звонков: начало, ответ, конец. Внешняя система получает POST с JSON.

Событие сначала кладётся в очередь (webhook_outbox) и уходит отдельным циклом службы AGI, чтобы
медленный или недоступный получатель не задерживал звонки. Сбой повторяется до MAX_ATTEMPTS раз
в течение часа. Если у получателя задан секрет, тело подписано HMAC-SHA256 в заголовке
X-Nodus-Signature (sha256=...).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import urllib.request
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import CallWebhook, Cdr, WebhookOutbox
from nodus.security import decrypt
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.webhook")
EVENTS = {"started": "call.started", "answered": "call.answered", "ended": "call.ended"}
MAX_ATTEMPTS = 5
FRESH = timedelta(hours=1)
Sender = Callable[[CallWebhook, bytes, dict[str, str]], None]


class HookError(ValueError):
    pass


def validate_url(url: str) -> str:
    url = url.strip()
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or len(url) > 500:
        raise HookError("Адрес: http:// или https://, с именем сервера")
    return url


def payload(db: Session, event: str, cdr: Cdr, **extra: Any) -> dict[str, Any]:
    return {
        "event": EVENTS[event],
        "at": clock.utcnow().isoformat(),
        "station": str(get_setting(db, "station.name")),
        "call": {
            "id": cdr.id, "uniqueid": cdr.uniqueid, "direction": cdr.direction,
            "caller": cdr.caller, "caller_name": cdr.caller_name, "callee": cdr.callee,
            "started_at": cdr.started_at.isoformat(),
            "answered_at": cdr.answered_at.isoformat() if cdr.answered_at else None,
            "answered_by": cdr.answered_by, "disposition": cdr.disposition,
            "duration": cdr.duration_seconds, "billsec": cdr.billsec,
            "trunk_id": cdr.trunk_id, **extra,
        },
    }  # fmt: skip


def enqueue(db: Session, event: str, cdr: Cdr, **extra: Any) -> int:
    """Положить событие в очередь для всех подходящих получателей."""
    hooks = db.scalars(select(CallWebhook).where(CallWebhook.enabled.is_(True))).all()
    n = 0
    body: dict[str, Any] | None = None
    for h in hooks:
        if event not in (h.events or []):
            continue
        body = body or payload(db, event, cdr, **extra)
        db.add(WebhookOutbox(hook_id=h.id, event=event, payload=body))
        n += 1
    return n


def _post(hook: CallWebhook, body: bytes, headers: dict[str, str]) -> None:
    req = urllib.request.Request(hook.url, data=body, method="POST")  # noqa: S310
    for k, v in headers.items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
        if r.status >= 300:
            raise OSError(f"ответ {r.status}")


def _headers(hook: CallWebhook, body: bytes, event: str) -> dict[str, str]:
    h = {"Content-Type": "application/json; charset=utf-8", "X-Nodus-Event": EVENTS[event]}
    if hook.secret_encrypted:
        key = decrypt(hook.secret_encrypted).encode()
        h["X-Nodus-Signature"] = "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()
    return h


def send_one(hook: CallWebhook, event: str, data: dict[str, Any], sender: Sender | None = None):
    body = json.dumps(data, ensure_ascii=False).encode()
    (sender or _post)(hook, body, _headers(hook, body, event))


def deliver(db: Session, sender: Sender | None = None) -> dict[str, int]:
    now = clock.utcnow()
    rows = db.scalars(
        select(WebhookOutbox)
        .where(WebhookOutbox.delivered_at.is_(None), WebhookOutbox.attempts < MAX_ATTEMPTS,
               WebhookOutbox.created_at > now - FRESH)
        .order_by(WebhookOutbox.id).limit(50)
    ).all()  # fmt: skip
    sent = failed = 0
    dead: set[int] = set()
    for r in rows:
        hook = db.get(CallWebhook, r.hook_id)
        if hook is None or not hook.enabled:
            r.delivered_at = now
            continue
        if hook.id in dead:  # получатель недоступен: остальные события к нему — в следующий раз
            continue
        try:
            send_one(hook, r.event, r.payload, sender)
            r.delivered_at = now
            hook.last_ok_at, hook.last_error = now, None
            sent += 1
        except Exception as e:  # noqa: BLE001
            r.attempts += 1
            hook.last_error = f"{type(e).__name__}: {e}"[:300]
            dead.add(hook.id)
            failed += 1
            log.warning("Webhook %s: %s", hook.name, hook.last_error)
    db.commit()
    return {"sent": sent, "failed": failed}


def purge(db: Session) -> int:
    now = clock.utcnow()
    n = db.execute(delete(WebhookOutbox).where(
        (WebhookOutbox.delivered_at < now - timedelta(days=1))
        | (WebhookOutbox.created_at < now - timedelta(days=2)))).rowcount  # fmt: skip
    db.commit()
    return n or 0
