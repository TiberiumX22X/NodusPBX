"""Настройки SIP: порты, сроки регистрации, таймеры сессий, DSCP, предел длительности вызова

Revision ID: 0027
Revises: 0026
"""
import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

SETTINGS = [
    ("sip.udp_port", "5060", "Порт SIP по UDP"),
    ("sip.tcp_port", "5060", "Порт SIP по TCP (0 — TCP выключен)"),
    ("sip.tls_port", "5061", "Порт SIP по TLS (работает, если есть сертификат)"),
    ("sip.reg_min", "60", "Минимальный срок регистрации телефона, с"),
    ("sip.reg_default", "3600", "Срок регистрации по умолчанию, с"),
    ("sip.reg_max", "7200", "Максимальный срок регистрации телефона, с"),
    ("sip.timers", '"yes"', "Таймеры сессий SIP: no — выключены, yes — по запросу, forced — всегда"),
    ("sip.session_expires", "1800", "Период обновления сессии SIP, с"),
    ("sip.session_min_se", "90", "Минимальный период обновления сессии SIP, с"),
    ("sip.dscp_signaling", '"cs0"', "Метка DSCP для сигнализации SIP (cs0 — без метки)"),
    ("sip.dscp_audio", '"cs0"', "Метка DSCP для голоса RTP (cs0 — без метки)"),
    ("calls.max_duration_seconds", "10800", "Предел длительности одного вызова, с (0 — без предела)"),
]


def upgrade() -> None:
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'sip.%' OR key = 'calls.max_duration_seconds'")
