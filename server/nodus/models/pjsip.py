"""Таблицы PJSIP realtime для Asterisk (res_config_odbc).

Исключение из правил схемы: имена таблиц и ключ id (строка) диктует Asterisk. Содержимое
таблиц не правится руками: asterisk_sync пересобирает его из добавочных и транков.
Контакты (ps_contacts) пишет сам Asterisk при регистрации телефонов.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from nodus.db import Base

YESNO = String(3)


class PsEndpoint(Base):
    __tablename__ = "ps_endpoints"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    transport: Mapped[str | None] = mapped_column(String(40))
    aors: Mapped[str | None] = mapped_column(String(200))
    auth: Mapped[str | None] = mapped_column(String(40))
    outbound_auth: Mapped[str | None] = mapped_column(String(40))
    context: Mapped[str | None] = mapped_column(String(40))
    disallow: Mapped[str | None] = mapped_column(String(200))
    allow: Mapped[str | None] = mapped_column(String(200))
    direct_media: Mapped[str | None] = mapped_column(YESNO)
    rtp_symmetric: Mapped[str | None] = mapped_column(YESNO)
    force_rport: Mapped[str | None] = mapped_column(YESNO)
    rewrite_contact: Mapped[str | None] = mapped_column(YESNO)
    ice_support: Mapped[str | None] = mapped_column(YESNO)
    callerid: Mapped[str | None] = mapped_column(String(40))
    dtmf_mode: Mapped[str | None] = mapped_column(String(20))
    media_encryption: Mapped[str | None] = mapped_column(String(20))
    media_encryption_optimistic: Mapped[str | None] = mapped_column(YESNO)
    identify_by: Mapped[str | None] = mapped_column(String(80))
    trust_id_inbound: Mapped[str | None] = mapped_column(YESNO)
    send_pai: Mapped[str | None] = mapped_column(YESNO)
    from_user: Mapped[str | None] = mapped_column(String(80))
    from_domain: Mapped[str | None] = mapped_column(String(190))
    allow_subscribe: Mapped[str | None] = mapped_column(YESNO)
    subscribe_context: Mapped[str | None] = mapped_column(String(80))
    set_var: Mapped[str | None] = mapped_column(Text)
    timers: Mapped[str | None] = mapped_column(String(40))
    timers_sess_expires: Mapped[int | None] = mapped_column(Integer)
    timers_min_se: Mapped[int | None] = mapped_column(Integer)
    tos_audio: Mapped[str | None] = mapped_column(String(10))
    webrtc: Mapped[str | None] = mapped_column(YESNO)
    use_avpf: Mapped[str | None] = mapped_column(YESNO)
    rtcp_mux: Mapped[str | None] = mapped_column(YESNO)
    media_use_received_transport: Mapped[str | None] = mapped_column(YESNO)
    dtls_auto_generate_cert: Mapped[str | None] = mapped_column(YESNO)
    dtls_verify: Mapped[str | None] = mapped_column(String(20))
    dtls_setup: Mapped[str | None] = mapped_column(String(20))


class PsAor(Base):
    __tablename__ = "ps_aors"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    max_contacts: Mapped[int | None] = mapped_column(Integer)
    remove_existing: Mapped[str | None] = mapped_column(YESNO)
    qualify_frequency: Mapped[int | None] = mapped_column(Integer)
    contact: Mapped[str | None] = mapped_column(String(255))
    support_path: Mapped[str | None] = mapped_column(YESNO)
    default_expiration: Mapped[int | None] = mapped_column(Integer)
    minimum_expiration: Mapped[int | None] = mapped_column(Integer)
    maximum_expiration: Mapped[int | None] = mapped_column(Integer)


class PsAuth(Base):
    __tablename__ = "ps_auths"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    auth_type: Mapped[str | None] = mapped_column(String(10))
    username: Mapped[str | None] = mapped_column(String(80))
    password: Mapped[str | None] = mapped_column(String(80))
    md5_cred: Mapped[str | None] = mapped_column(String(40))
    realm: Mapped[str | None] = mapped_column(String(40))


class PsEndpointIdIp(Base):
    __tablename__ = "ps_endpoint_id_ips"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    endpoint: Mapped[str | None] = mapped_column(String(40))
    match: Mapped[str | None] = mapped_column(String(80))
    srv_lookups: Mapped[str | None] = mapped_column(YESNO)


class PsRegistration(Base):
    __tablename__ = "ps_registrations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    client_uri: Mapped[str | None] = mapped_column(String(255))
    server_uri: Mapped[str | None] = mapped_column(String(255))
    contact_user: Mapped[str | None] = mapped_column(String(40))
    outbound_auth: Mapped[str | None] = mapped_column(String(40))
    transport: Mapped[str | None] = mapped_column(String(40))
    expiration: Mapped[int | None] = mapped_column(Integer)
    retry_interval: Mapped[int | None] = mapped_column(Integer)
    max_retries: Mapped[int | None] = mapped_column(Integer)
    auth_rejection_permanent: Mapped[str | None] = mapped_column(YESNO)
    support_path: Mapped[str | None] = mapped_column(YESNO)


class PsContact(Base):
    """Регистрации телефонов: строки создаёт и удаляет Asterisk."""

    __tablename__ = "ps_contacts"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    uri: Mapped[str | None] = mapped_column(String(511))
    expiration_time: Mapped[int | None] = mapped_column(BigInteger)
    qualify_frequency: Mapped[int | None] = mapped_column(Integer)
    outbound_proxy: Mapped[str | None] = mapped_column(String(256))
    path: Mapped[str | None] = mapped_column(Text)
    user_agent: Mapped[str | None] = mapped_column(String(255))
    qualify_timeout: Mapped[float | None] = mapped_column(Float)
    reg_server: Mapped[str | None] = mapped_column(String(255))
    authenticate_qualify: Mapped[str | None] = mapped_column(YESNO)
    via_addr: Mapped[str | None] = mapped_column(String(40))
    via_port: Mapped[int | None] = mapped_column(Integer)
    call_id: Mapped[str | None] = mapped_column(String(255))
    endpoint: Mapped[str | None] = mapped_column(String(40))
    prune_on_boot: Mapped[str | None] = mapped_column(YESNO)
    qualify_2xx_only: Mapped[str | None] = mapped_column(YESNO)


class AstQueue(Base):
    """Очередь для app_queue (realtime). Собирается из call_queues, руками не правится."""

    __tablename__ = "queues"

    name: Mapped[str] = mapped_column(String(128), primary_key=True)
    strategy: Mapped[str | None] = mapped_column(String(128))
    timeout: Mapped[int | None] = mapped_column(Integer)
    retry: Mapped[int | None] = mapped_column(Integer)
    wrapuptime: Mapped[int | None] = mapped_column(Integer)
    maxlen: Mapped[int | None] = mapped_column(Integer)
    ringinuse: Mapped[str | None] = mapped_column(String(5))
    joinempty: Mapped[str | None] = mapped_column(String(128))
    leavewhenempty: Mapped[str | None] = mapped_column(String(128))
    announce_position: Mapped[str | None] = mapped_column(String(10))
    announce_frequency: Mapped[int | None] = mapped_column(Integer)
    musiconhold: Mapped[str | None] = mapped_column(String(128))


    queue_youarenext: Mapped[str | None] = mapped_column(String(512))
    queue_thereare: Mapped[str | None] = mapped_column(String(512))
    queue_callswaiting: Mapped[str | None] = mapped_column(String(512))
    queue_holdtime: Mapped[str | None] = mapped_column(String(512))
    queue_minutes: Mapped[str | None] = mapped_column(String(512))
    queue_minute: Mapped[str | None] = mapped_column(String(512))
    queue_seconds: Mapped[str | None] = mapped_column(String(512))
    queue_thankyou: Mapped[str | None] = mapped_column(String(512))
    queue_callerannounce: Mapped[str | None] = mapped_column(String(512))


    periodic_announce: Mapped[str | None] = mapped_column(String(512))
    periodic_announce_frequency: Mapped[int | None] = mapped_column(Integer)


class AstQueueMember(Base):
    __tablename__ = "queue_members"

    uniqueid: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    queue_name: Mapped[str] = mapped_column(String(128))
    interface: Mapped[str] = mapped_column(String(128))
    membername: Mapped[str | None] = mapped_column(String(128))
    state_interface: Mapped[str | None] = mapped_column(String(128))
    penalty: Mapped[int | None] = mapped_column(Integer)
    paused: Mapped[int | None] = mapped_column(Integer)
    reason_paused: Mapped[str | None] = mapped_column(String(80))
