"""Голосовая почта: ящик включается у добавочного; если он не ответил, звонящий оставляет сообщение.

Запись делает Asterisk (Record) в папку voicemail.dir/<номер>/; после отбоя служба AGI заносит
сообщение в базу. Сообщение слушают в портале; если у ящика задана почта, оно уходит письмом
(файлом или только уведомлением) через почтовый сервер первого включённого канала «e-mail».
"""

from __future__ import annotations

import logging
import os
import secrets
import smtplib
import ssl
import wave
from collections.abc import Callable
from datetime import timedelta
from email.message import EmailMessage
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus.models import (
    Extension,
    NotificationChannel,
    SoundFile,
    VoicemailBox,
    VoicemailMessage,
)
from nodus.security import decrypt
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.voicemail")
MIN_SECONDS = 1
MAX_ATTEMPTS = 5
MAX_ATTACH = 10 * 1024 * 1024
MailSender = Callable[[NotificationChannel, EmailMessage], None]


def vm_dir(db: Session) -> str:
    return str(get_setting(db, "voicemail.dir")).rstrip("/")


def box_of(db: Session, ext: Extension) -> VoicemailBox | None:
    box = db.scalar(select(VoicemailBox).where(VoicemailBox.extension_id == ext.id))
    return box if box is not None and box.enabled else None


def _greeting(db: Session, sound_id: int | None) -> str:
    if not sound_id or db.get(SoundFile, sound_id) is None:
        return ""
    base = os.path.join(str(get_setting(db, "ivr.sounds_dir")), str(sound_id))
    return base if os.path.exists(base + ".wav") else ""


def attach(db: Session, plan: dict[str, Any], ext: Extension) -> None:
    """Если у добавочного включён ящик, план получает «после гудков — запись сообщения»."""
    if plan.get("action") != "dial":
        return
    box = box_of(db, ext)
    if box is None:
        return
    folder = os.path.join(vm_dir(db), ext.number)
    try:
        os.makedirs(folder, mode=0o2775, exist_ok=True)
        os.chmod(folder, 0o2775)  # noqa: S103
    except OSError:
        log.warning("Не удалось создать папку %s", folder)
    stamp = clock.utcnow().strftime("%Y%m%d-%H%M%S")
    from nodus.sound_library import selected
    plan["voicemail"] = {
        "ext": ext.number,
        "greeting": _greeting(db, box.greeting_sound_id) or selected(db,"vm_greeting") or "",
        "file": os.path.join(folder, f"{stamp}-{secrets.token_hex(3)}"),
        "max": int(get_setting(db, "voicemail.max_seconds")),
    }


def vm_vars(plan: dict[str, Any]) -> dict[str, str]:
    vm = plan.get("voicemail")
    if not vm:
        return {}
    return {"NODUS_VM": vm["ext"], "NODUS_VM_GREET": vm["greeting"],
            "NODUS_VM_FILE": vm["file"], "NODUS_VM_MAX": str(vm["max"])}  # fmt: skip


def _wav_seconds(path: str) -> int:
    try:
        with wave.open(path, "rb") as w:
            return int(w.getnframes() / max(1, w.getframerate()))
    except (wave.Error, EOFError, OSError):
        return 0


def _inside(db: Session, path: str) -> bool:
    base = os.path.realpath(vm_dir(db)) + os.sep
    return os.path.realpath(path).startswith(base)


def register(
    db: Session, number: str, path: str, caller: str, caller_name: str
) -> VoicemailMessage | None:
    """Занести записанное сообщение. Пустую запись (звонящий сразу положил трубку) удаляем."""
    ext = db.scalar(
        select(Extension).where(Extension.number == number, Extension.is_deleted.is_(False))
    )
    if ext is None or not path.endswith(".wav") or not _inside(db, path):
        return None
    if not os.path.exists(path):
        return None
    seconds = _wav_seconds(path)
    if seconds < MIN_SECONDS:
        try:
            os.remove(path)
        except OSError:
            pass
        return None
    msg = VoicemailMessage(extension_id=ext.id, caller=caller[:64], caller_name=caller_name[:128],
                           path=path, seconds=seconds)  # fmt: skip
    db.add(msg)
    db.flush()
    return msg


def forget_file(msg: VoicemailMessage) -> None:
    try:
        os.remove(msg.path)
    except FileNotFoundError:
        pass


def smtp_channel(db: Session) -> NotificationChannel | None:
    return db.scalar(
        select(NotificationChannel)
        .where(NotificationChannel.kind == "email", NotificationChannel.enabled.is_(True))
        .order_by(NotificationChannel.id)
        .limit(1)
    )


def _send_smtp(ch: NotificationChannel, msg: EmailMessage) -> None:
    c = ch.config
    pw = decrypt(ch.secret_encrypted) if ch.secret_encrypted else None
    ctx = ssl.create_default_context()
    if c["security"] == "ssl":
        smtp: smtplib.SMTP = smtplib.SMTP_SSL(c["host"], c["port"], timeout=20, context=ctx)
    else:
        smtp = smtplib.SMTP(c["host"], c["port"], timeout=20)
    with smtp:
        if c["security"] == "starttls":
            smtp.starttls(context=ctx)
        if c.get("username"):
            smtp.login(c["username"], pw or "")
        smtp.send_message(msg)


def build_mail(
    ch: NotificationChannel, box: VoicemailBox, ext: Extension, m: VoicemailMessage, station: str
) -> EmailMessage:
    who = f"{m.caller_name} {m.caller}".strip() or "неизвестного номера"
    msg = EmailMessage()
    msg["Subject"] = f"[{station}] Голосовое сообщение для {ext.number} от {who}"[:200]
    msg["From"], msg["To"] = ch.config["from"], box.email
    when = m.created_at.strftime("%d.%m.%Y %H:%M")
    msg.set_content(
        f"Для {ext.number} ({ext.name}) оставлено голосовое сообщение.\n"
        f"От: {who}\nКогда: {when} (UTC)\nДлительность: {m.seconds} с\n"
        + ("" if box.attach else "Послушать можно в портале станции.\n")
    )
    if box.attach and os.path.exists(m.path) and os.path.getsize(m.path) <= MAX_ATTACH:
        with open(m.path, "rb") as f:
            msg.add_attachment(f.read(), maintype="audio", subtype="wav",
                               filename=f"{ext.number}-{m.id}.wav")  # fmt: skip
    return msg


def send_pending(db: Session, sender: MailSender | None = None) -> dict[str, int]:
    """Разослать письма по новым сообщениям; сбой повторяется до MAX_ATTEMPTS раз."""
    ch = smtp_channel(db)
    if ch is None:
        return {"sent": 0, "failed": 0}
    sender = sender or _send_smtp
    station = str(get_setting(db, "station.name"))
    rows = db.execute(
        select(VoicemailMessage, VoicemailBox, Extension)
        .join(VoicemailBox, VoicemailBox.extension_id == VoicemailMessage.extension_id)
        .join(Extension, Extension.id == VoicemailMessage.extension_id)
        .where(
            VoicemailMessage.emailed_at.is_(None),
            VoicemailMessage.email_attempts < MAX_ATTEMPTS,
            VoicemailBox.email.is_not(None),
            VoicemailBox.email != "",
            VoicemailMessage.created_at > clock.utcnow() - timedelta(days=2),
        )
        .order_by(VoicemailMessage.id).limit(20)
    ).all()  # fmt: skip
    sent = failed = 0
    for m, box, ext in rows:
        try:
            sender(ch, build_mail(ch, box, ext, m, station))
            m.emailed_at, m.email_error = clock.utcnow(), None
            sent += 1
        except Exception as e:  # noqa: BLE001
            m.email_attempts += 1
            m.email_error = f"{type(e).__name__}: {e}"[:300]
            failed += 1
            log.warning("Письмо о сообщении %s: %s", m.id, m.email_error)
    db.commit()
    return {"sent": sent, "failed": failed}


def purge(db: Session) -> int:
    cutoff = clock.utcnow() - timedelta(days=int(get_setting(db, "voicemail.keep_days")))
    old = list(db.scalars(select(VoicemailMessage).where(VoicemailMessage.created_at < cutoff)))
    for m in old:
        forget_file(m)
        db.delete(m)
    db.commit()
    return len(old)
