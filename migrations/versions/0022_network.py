"""Сеть станции: адрес привязки SIP, локальные сети, внешний адрес (NAT), диапазон RTP

Revision ID: 0022
Revises: 0021
"""
import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

SETTINGS = [
    ("network.sip_bind", '"0.0.0.0"', "Адрес, на котором станция слушает SIP (0.0.0.0 — все интерфейсы)"),
    ("network.local_nets", '["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]',
     "Локальные сети: для их абонентов внешний адрес не подставляется"),
    ("network.wan_address", '""', "Внешний IP-адрес станции для абонентов вне локальных сетей (NAT, второй сетевой порт)"),
    ("network.rtp_start", "10000", "Начало диапазона портов RTP (голос)"),
    ("network.rtp_end", "20000", "Конец диапазона портов RTP"),
]


def upgrade() -> None:
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'network.%'")
