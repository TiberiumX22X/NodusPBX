"""Синхронизация настроек Asterisk: из добавочных и транков строятся таблицы PJSIP realtime.

Пересборка срабатывает после каждого коммита, который затронул добавочные, пароли, транки или
настройки. Пароли добавочных попадают в Asterisk только как md5(имя:область:пароль).
Пароль транка нужен открытым: его предъявляют провайдеру.
"""

from __future__ import annotations

import hashlib
import logging
import os
import subprocess
from typing import Any

from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session

from nodus.models import (
    AstQueue,
    AstQueueMember,
    CallQueue,
    CallQueueMember,
    Extension,
    ExtensionSecret,
    PsAor,
    PsAuth,
    PsEndpoint,
    PsEndpointIdIp,
    PsRegistration,
    Trunk,
)
from nodus.security import decrypt
from nodus.settings_store import get_setting

log = logging.getLogger("nodus.asterisk_sync")
WATCHED = {
    "extensions", "extension_secrets", "trunks", "settings", "call_queues", "call_queue_members",
}  # fmt: skip
# телефон-в-браузере: DTLS-SRTP, ICE, мультиплекс RTCP (требования браузеров)
WEBRTC = {
    "webrtc": "yes", "use_avpf": "yes", "rtcp_mux": "yes", "ice_support": "yes",
    "media_use_received_transport": "yes", "dtls_auto_generate_cert": "yes",
    "dtls_verify": "fingerprint", "dtls_setup": "actpass", "media_encryption": "dtls",
    "media_encryption_optimistic": "no",
}  # fmt: skip
TRANSPORTS = {"udp": "transport-udp", "tcp": "transport-tcp", "tls": "transport-tls"}


def queue_name(queue_id: int) -> str:
    return f"nodus-{queue_id}"


def trunk_endpoint(trunk_id: int) -> str:
    return f"trunk-{trunk_id}"


def _yn(v: bool) -> str:
    return "yes" if v else "no"


CALLERID_MAX = 40  # длина поля callerid в таблице ps_endpoints


def callerid_string(name: str, number: str) -> str:
    """`"Имя" <номер>` не длиннее поля в базе: обрезается имя, номер остаётся целым.

    Раньше обрезалась вся строка, и у длинного имени пропадали номер и закрывающие скобки."""
    clean = "".join(ch for ch in name if ch.isprintable() and ch not in '"\\<>').strip()
    room = CALLERID_MAX - len(number) - 5  # две кавычки, пробел, две угловые скобки
    clean = clean[: max(room, 0)].rstrip()
    return f'"{clean}" <{number}>' if clean else f"<{number}>"


def md5_cred(user: str, realm: str, password: str) -> str:
    return hashlib.md5(f"{user}:{realm}:{password}".encode()).hexdigest()  # noqa: S324


def _allow(codecs: str) -> str:
    return ",".join(c.strip() for c in codecs.split(",") if c.strip())


def build(db: Session) -> dict[str, list[Any]]:
    realm = str(get_setting(db, "asterisk.realm"))
    codecs = str(get_setting(db, "asterisk.codecs"))
    qualify = int(get_setting(db, "asterisk.qualify_seconds"))
    sip = {
        "timers": str(get_setting(db, "sip.timers")),
        "timers_sess_expires": int(get_setting(db, "sip.session_expires")),
        "timers_min_se": int(get_setting(db, "sip.session_min_se")),
    }
    pai = "yes" if get_setting(db, "sip.send_pai") == "yes" else "no"
    dscp = str(get_setting(db, "sip.dscp_audio"))
    if dscp != "cs0":
        sip["tos_audio"] = dscp
    reg = {
        "minimum_expiration": int(get_setting(db, "sip.reg_min")),
        "default_expiration": int(get_setting(db, "sip.reg_default")),
        "maximum_expiration": int(get_setting(db, "sip.reg_max")),
    }
    out: dict[str, list[Any]] = {
        k: [] for k in ("endpoints", "aors", "auths", "ids", "regs", "queues", "qmembers")
    }
    _build_queues(db, out)
    secrets = {s.extension_id: s.secret_value for s in db.scalars(select(ExtensionSecret))}
    exts = db.scalars(
        select(Extension)
        .where(Extension.is_deleted.is_(False), Extension.status == "active")
        .order_by(Extension.number)
    )
    for e in exts:
        key = e.number
        enc = secrets.get(e.id)
        if enc is None:
            continue
        out["auths"].append(PsAuth(id=key, auth_type="md5", username=key, realm=realm,
                                   md5_cred=md5_cred(key, realm, decrypt(enc))))  # fmt: skip
        out["aors"].append(PsAor(id=key, max_contacts=e.max_registrations, remove_existing="yes",
                                 qualify_frequency=qualify, support_path="no", **reg))  # fmt: skip
        ep = PsEndpoint(
            id=key,
            transport=TRANSPORTS["tls"] if e.tls_mode == "required" else None,
            aors=key,
            auth=key,
            context="from-internal",
            disallow="all",
            allow=_allow(codecs),
            direct_media="no",
            rtp_symmetric="yes",
            force_rport="yes",
            rewrite_contact="yes",
            ice_support="no",
            callerid=callerid_string(e.name, e.number),
            dtmf_mode="rfc4733",
            media_encryption="sdes" if e.srtp_mode != "off" else "no",
            media_encryption_optimistic=_yn(e.srtp_mode == "optional"),
            identify_by="username,auth_username",
            trust_id_inbound="no",
            send_pai=pai,
            set_var=f"NODUS_EXT={e.number}",
            **sip,
        )
        for k, v in (WEBRTC if e.webrtc else {}).items():
            setattr(ep, k, v)
        out["endpoints"].append(ep)
    trunks = db.scalars(
        select(Trunk).where(Trunk.is_deleted.is_(False), Trunk.enabled.is_(True)).order_by(Trunk.id)
    )
    for t in trunks:
        tid = trunk_endpoint(t.id)
        tr = TRANSPORTS[t.transport]
        out["aors"].append(
            PsAor(
                id=tid,
                max_contacts=1,
                qualify_frequency=qualify,
                contact=f"sip:{t.host}:{t.port}"
                + (";transport=" + t.transport if t.transport != "udp" else ""),
            )  # fmt: skip
        )
        has_auth = bool(t.auth_user and t.auth_password_encrypted)
        if has_auth:
            out["auths"].append(
                PsAuth(
                    id=tid,
                    auth_type="userpass",
                    username=t.auth_user,
                    password=decrypt(t.auth_password_encrypted),
                )  # fmt: skip
            )
        out["endpoints"].append(
            PsEndpoint(
                id=tid,
                transport=tr,
                aors=tid,
                outbound_auth=tid if has_auth else None,
                context="from-trunk",
                disallow="all",
                allow=_allow(",".join(t.codecs or []) or codecs),
                direct_media="no",
                rtp_symmetric="yes",
                force_rport="yes",
                rewrite_contact="yes",
                dtmf_mode="rfc4733",
                identify_by="ip",
                send_pai=pai,
                from_user=t.auth_user if has_auth else None,
                set_var=f"NODUS_TRUNK={t.id}",
                **sip,
            )
        )
        out["ids"].append(PsEndpointIdIp(id=tid, endpoint=tid, match=t.host, srv_lookups="no"))
        if t.register and has_auth:
            out["regs"].append(
                PsRegistration(
                    id=tid,
                    client_uri=f"sip:{t.auth_user}@{t.host}:{t.port}",
                    server_uri=f"sip:{t.host}:{t.port}",
                    outbound_auth=tid,
                    transport=tr,
                    expiration=3600,
                    retry_interval=60,
                    max_retries=10,
                    auth_rejection_permanent="no",
                )
            )
    return out


def queue_sounds(db):
    from nodus.sound_library import QUEUE, choices, selected

    assigned = choices(db)
    result = {
        "queue_" + key: selected(db, "queue." + key, assigned) for key in QUEUE if key != "periodic"
    }
    result["periodic_announce"] = selected(db, "queue.periodic", assigned)
    result["periodic_announce_frequency"] = (
        int(get_setting(db, "sounds.periodic_seconds")) if result["periodic_announce"] else 0
    )
    return result


def _build_queues(db: Session, out: dict[str, list[Any]]) -> None:
    blocked = "paused,unavailable,invalid"
    for q in db.scalars(select(CallQueue)):
        name = queue_name(q.id)
        out["queues"].append(
            AstQueue(
                **queue_sounds(db),
                name=name, strategy=q.strategy, timeout=q.agent_timeout, retry=1,
                wrapuptime=q.wrapup_seconds, maxlen=q.max_length, ringinuse="no",
                joinempty="yes" if q.join_empty else blocked,
                leavewhenempty="no" if q.join_empty else blocked,
                announce_position="yes" if q.announce_position else "no",
                announce_frequency=q.announce_seconds if q.announce_position else 0,
                musiconhold="default",
            )
        )  # fmt: skip
        members = db.execute(
            select(Extension, CallQueueMember.penalty)
            .join(CallQueueMember, CallQueueMember.extension_id == Extension.id)
            .where(
                CallQueueMember.queue_id == q.id,
                Extension.is_deleted.is_(False),
                Extension.status == "active",
            )
            .order_by(CallQueueMember.id)
        ).all()
        for e, penalty in members:
            out["qmembers"].append(
                AstQueueMember(queue_name=name, interface=f"PJSIP/{e.number}",
                               membername=e.name[:128], state_interface=f"PJSIP/{e.number}",
                               penalty=penalty, paused=0)
            )  # fmt: skip


def sync(db: Session) -> dict[str, int]:
    """Полная пересборка таблиц PJSIP в одной транзакции."""
    rows = build(db)
    for model in (
        PsRegistration,
        PsEndpointIdIp,
        PsEndpoint,
        PsAor,
        PsAuth,
        AstQueueMember,
        AstQueue,
    ):
        db.execute(delete(model))
    for key in ("auths", "aors", "endpoints", "ids", "regs", "queues", "qmembers"):
        db.add_all(rows[key])
    db.commit()
    return {k: len(v) for k, v in rows.items()}


def _reload() -> None:
    cmd = os.environ.get("NODUS_ASTERISK_RELOAD")
    if not cmd:
        return
    try:
        subprocess.run(cmd, shell=True, check=False, timeout=15)  # noqa: S602
    except (OSError, subprocess.SubprocessError):
        log.exception("Не удалось перечитать настройки Asterisk")


def install_hooks() -> None:
    """После коммита, затронувшего настройки телефонии, пересобрать таблицы PJSIP."""

    @event.listens_for(Session, "after_flush")
    def _flag(session: Session, _ctx: Any) -> None:
        for obj in (*session.new, *session.dirty, *session.deleted):
            if getattr(obj, "__tablename__", None) in WATCHED:
                session.info["asterisk_dirty"] = True
                return

    @event.listens_for(Session, "after_rollback")
    def _clear(session: Session) -> None:
        session.info.pop("asterisk_dirty", None)

    @event.listens_for(Session, "after_commit")
    def _run(session: Session) -> None:
        if not session.info.pop("asterisk_dirty", False):
            return
        try:
            with Session(session.get_bind()) as own:
                sync(own)
            _reload()
        except Exception:
            log.exception("Не удалось обновить таблицы PJSIP")
