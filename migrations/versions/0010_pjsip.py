"""Таблицы PJSIP realtime для Asterisk и настройки asterisk.*

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-04 10:02:11.102123
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


# Схема ps_* повторяет собственную схему Asterisk 22 (contrib/ast-db-manage): Asterisk читает
# и пишет эти таблицы сам, поэтому набор и размеры колонок менять нельзя. Перечислимые типы
# заменены на varchar — Asterisk работает с ними как с текстом.
TABLES = (
    "ps_aors",
    "ps_auths",
    "ps_contacts",
    "ps_endpoint_id_ips",
    "ps_endpoints",
    "ps_registrations",
)
DDL = r"""
CREATE TABLE ps_aors (
    id character varying(255) NOT NULL,
    contact character varying(255),
    default_expiration integer,
    mailboxes character varying(80),
    max_contacts integer,
    minimum_expiration integer,
    remove_existing character varying(40),
    qualify_frequency integer,
    authenticate_qualify character varying(40),
    maximum_expiration integer,
    outbound_proxy character varying(255),
    support_path character varying(40),
    qualify_timeout double precision,
    voicemail_extension character varying(40),
    remove_unavailable character varying(40),
    qualify_2xx_only character varying(40)
);

ALTER TABLE ONLY ps_aors
    ADD CONSTRAINT ps_aors_id_key UNIQUE (id);

CREATE INDEX ps_aors_id ON ps_aors USING btree (id);

CREATE INDEX ps_aors_qualifyfreq_contact ON ps_aors USING btree (qualify_frequency, contact);

CREATE TABLE ps_auths (
    id character varying(255) NOT NULL,
    auth_type character varying(40),
    nonce_lifetime integer,
    md5_cred character varying(40),
    password character varying(80),
    realm character varying(255),
    username character varying(40),
    refresh_token character varying(255),
    oauth_clientid character varying(255),
    oauth_secret character varying(255),
    password_digest character varying(1024),
    supported_algorithms_uas character varying(1024),
    supported_algorithms_uac character varying(1024)
);

ALTER TABLE ONLY ps_auths
    ADD CONSTRAINT ps_auths_id_key UNIQUE (id);

CREATE INDEX ps_auths_id ON ps_auths USING btree (id);

CREATE TABLE ps_contacts (
    id character varying(255) NOT NULL,
    uri character varying(511),
    expiration_time bigint,
    qualify_frequency integer,
    outbound_proxy character varying(255),
    path text,
    user_agent character varying(255),
    qualify_timeout double precision,
    reg_server character varying(255),
    authenticate_qualify character varying(40),
    via_addr character varying(40),
    via_port integer,
    call_id character varying(255),
    endpoint character varying(255),
    prune_on_boot character varying(40),
    qualify_2xx_only character varying(40)
);

ALTER TABLE ONLY ps_contacts
    ADD CONSTRAINT ps_contacts_id_key UNIQUE (id);

ALTER TABLE ONLY ps_contacts
    ADD CONSTRAINT ps_contacts_uq UNIQUE (id, reg_server);

CREATE INDEX ps_contacts_id ON ps_contacts USING btree (id);

CREATE INDEX ps_contacts_qualifyfreq_exp ON ps_contacts USING btree (qualify_frequency, expiration_time);

CREATE TABLE ps_endpoint_id_ips (
    id character varying(255) NOT NULL,
    endpoint character varying(255),
    match character varying(80),
    srv_lookups character varying(40),
    match_header character varying(255),
    match_request_uri character varying(255)
);

ALTER TABLE ONLY ps_endpoint_id_ips
    ADD CONSTRAINT ps_endpoint_id_ips_id_key UNIQUE (id);

CREATE INDEX ps_endpoint_id_ips_id ON ps_endpoint_id_ips USING btree (id);

CREATE TABLE ps_endpoints (
    id character varying(255) NOT NULL,
    transport character varying(40),
    aors character varying(2048),
    auth character varying(255),
    context character varying(40),
    disallow character varying(200),
    allow character varying(200),
    direct_media character varying(40),
    connected_line_method character varying(40),
    direct_media_method character varying(40),
    direct_media_glare_mitigation character varying(40),
    disable_direct_media_on_nat character varying(40),
    dtmf_mode character varying(40),
    external_media_address character varying(40),
    force_rport character varying(40),
    ice_support character varying(40),
    identify_by character varying(80),
    mailboxes character varying(40),
    moh_suggest character varying(40),
    outbound_auth character varying(255),
    outbound_proxy character varying(255),
    rewrite_contact character varying(40),
    rtp_ipv6 character varying(40),
    rtp_symmetric character varying(40),
    send_diversion character varying(40),
    send_pai character varying(40),
    send_rpid character varying(40),
    timers_min_se integer,
    timers character varying(40),
    timers_sess_expires integer,
    callerid character varying(40),
    callerid_privacy character varying(40),
    callerid_tag character varying(40),
    "100rel" character varying(40),
    aggregate_mwi character varying(40),
    trust_id_inbound character varying(40),
    trust_id_outbound character varying(40),
    use_ptime character varying(40),
    use_avpf character varying(40),
    media_encryption character varying(40),
    inband_progress character varying(40),
    call_group character varying(40),
    pickup_group character varying(40),
    named_call_group character varying(40),
    named_pickup_group character varying(40),
    device_state_busy_at integer,
    fax_detect character varying(40),
    t38_udptl character varying(40),
    t38_udptl_ec character varying(40),
    t38_udptl_maxdatagram integer,
    t38_udptl_nat character varying(40),
    t38_udptl_ipv6 character varying(40),
    tone_zone character varying(40),
    language character varying(40),
    one_touch_recording character varying(40),
    record_on_feature character varying(40),
    record_off_feature character varying(40),
    rtp_engine character varying(40),
    allow_transfer character varying(40),
    allow_subscribe character varying(40),
    sdp_owner character varying(40),
    sdp_session character varying(40),
    tos_audio character varying(10),
    tos_video character varying(10),
    sub_min_expiry integer,
    from_domain character varying(40),
    from_user character varying(40),
    mwi_from_user character varying(40),
    dtls_verify character varying(40),
    dtls_rekey character varying(40),
    dtls_cert_file character varying(200),
    dtls_private_key character varying(200),
    dtls_cipher character varying(200),
    dtls_ca_file character varying(200),
    dtls_ca_path character varying(200),
    dtls_setup character varying(40),
    srtp_tag_32 character varying(40),
    media_address character varying(40),
    redirect_method character varying(40),
    set_var text,
    cos_audio integer,
    cos_video integer,
    message_context character varying(40),
    force_avp character varying(40),
    media_use_received_transport character varying(40),
    accountcode character varying(80),
    user_eq_phone character varying(40),
    moh_passthrough character varying(40),
    media_encryption_optimistic character varying(40),
    rpid_immediate character varying(40),
    g726_non_standard character varying(40),
    rtp_keepalive integer,
    rtp_timeout integer,
    rtp_timeout_hold integer,
    bind_rtp_to_media_address character varying(40),
    voicemail_extension character varying(40),
    mwi_subscribe_replaces_unsolicited character varying(40),
    deny character varying(95),
    permit character varying(95),
    acl character varying(40),
    contact_deny character varying(95),
    contact_permit character varying(95),
    contact_acl character varying(40),
    subscribe_context character varying(40),
    fax_detect_timeout integer,
    contact_user character varying(80),
    preferred_codec_only character varying(40),
    asymmetric_rtp_codec character varying(40),
    rtcp_mux character varying(40),
    allow_overlap character varying(40),
    refer_blind_progress character varying(40),
    notify_early_inuse_ringing character varying(40),
    max_audio_streams integer,
    max_video_streams integer,
    webrtc character varying(40),
    dtls_fingerprint character varying(40),
    incoming_mwi_mailbox character varying(40),
    bundle character varying(40),
    dtls_auto_generate_cert character varying(40),
    follow_early_media_fork character varying(40),
    accept_multiple_sdp_answers character varying(40),
    suppress_q850_reason_headers character varying(40),
    trust_connected_line character varying(40),
    send_connected_line character varying(40),
    ignore_183_without_sdp character varying(40),
    codec_prefs_incoming_offer character varying(128),
    codec_prefs_outgoing_offer character varying(128),
    codec_prefs_incoming_answer character varying(128),
    codec_prefs_outgoing_answer character varying(128),
    stir_shaken character varying(40),
    send_history_info character varying(40),
    allow_unauthenticated_options character varying(40),
    t38_bind_udptl_to_media_address character varying(40),
    geoloc_incoming_call_profile character varying(80),
    geoloc_outgoing_call_profile character varying(80),
    incoming_call_offer_pref character varying(40),
    outgoing_call_offer_pref character varying(40),
    stir_shaken_profile character varying(80),
    security_negotiation character varying(40),
    security_mechanisms character varying(512),
    send_aoc character varying(40),
    overlap_context character varying(80),
    tenantid character varying(80),
    suppress_moh_on_sendonly character varying(40)
);

ALTER TABLE ONLY ps_endpoints
    ADD CONSTRAINT ps_endpoints_id_key UNIQUE (id);

CREATE INDEX ps_endpoints_id ON ps_endpoints USING btree (id);

CREATE TABLE ps_registrations (
    id character varying(255) NOT NULL,
    auth_rejection_permanent character varying(40),
    client_uri character varying(255),
    contact_user character varying(40),
    expiration integer,
    max_retries integer,
    outbound_auth character varying(255),
    outbound_proxy character varying(255),
    retry_interval integer,
    forbidden_retry_interval integer,
    server_uri character varying(255),
    transport character varying(40),
    support_path character varying(40),
    fatal_retry_interval integer,
    line character varying(40),
    endpoint character varying(255),
    support_outbound character varying(40),
    contact_header_params character varying(255),
    max_random_initial_delay integer,
    security_negotiation character varying(40),
    security_mechanisms character varying(512),
    user_agent character varying(255)
);

ALTER TABLE ONLY ps_registrations
    ADD CONSTRAINT ps_registrations_id_key UNIQUE (id);

CREATE INDEX ps_registrations_id ON ps_registrations USING btree (id);
"""


def upgrade() -> None:
    for stmt in DDL.split(";\n"):
        if stmt.strip():
            op.execute(stmt.strip())
    op.add_column(
        "ring_groups", sa.Column("last_extension_id", sa.BigInteger(), nullable=True)
    )
    bind = op.get_bind()
    for key, value, description in SETTINGS:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"
            ),
            {"k": key, "v": json.dumps(value), "d": description},
        )


SETTINGS = [
    ("asterisk.realm", "nodus", "Область (realm) SIP-аутентификации добавочных"),
    ("asterisk.codecs", "alaw,ulaw", "Кодеки добавочных по умолчанию, через запятую"),
    (
        "asterisk.qualify_seconds",
        60,
        "Период проверки доступности телефонов, с (0 — выключено)",
    ),
    ("asterisk.ring_timeout", 30, "Сколько звонить на добавочный, с"),
    ("asterisk.agi_port", 4573, "Порт службы AGI на этом узле"),
]


def downgrade() -> None:
    for t in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t}")
    op.drop_column("ring_groups", "last_extension_id")
    op.execute("DELETE FROM settings WHERE key LIKE 'asterisk.%'")
