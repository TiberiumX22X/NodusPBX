"""сетевая защита (nftables): сети, правила для служб, настройки

Revision ID: 0054
Revises: 0053
"""
import sqlalchemy as sa
from alembic import op

revision = '0054'
down_revision = '0053'
branch_labels = None
depends_on = None

SERVICES = ('{"portal": {"mode": "nets", "nets": []}, "ssh": {"mode": "nets", "nets": []}, '
            '"sip": {"mode": "nets", "nets": []}, "rtp": {"mode": "nets", "nets": []}}')
SETTINGS = [
    ("firewall.services", SERVICES, "Кому открыты службы станции: all, nets (выбранные сети) или closed"),
    ("firewall.confirm_seconds", "120", "Сколько секунд ждать подтверждения новых правил; потом откат"),
    ("firewall.ssh_port", "22", "Порт SSH станции"),
    ("firewall.ssh_per_minute", "10", "Новых соединений SSH в минуту с одного адреса; 0 — без ограничения"),
    ("firewall.portal_per_minute", "120", "Новых соединений с порталом в минуту с одного адреса; 0 — без ограничения"),
    ("firewall.ban_minutes", "10", "На сколько минут закрывать адрес, превысивший ограничение"),
    ("firewall.icmp", "true", "Отвечать на ping (ограниченно)"),
    ("firewall.last_applied", "{}", "Итог последнего применения правил"),
]


def upgrade() -> None:
    op.create_table(
        "firewall_nets",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("cidr", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
    )
    op.create_index("uq_firewall_nets_name", "firewall_nets", ["name"], unique=True)
    op.create_index("uq_firewall_nets_cidr", "firewall_nets", ["cidr"], unique=True)
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )
    bind.execute(
        sa.text("INSERT INTO settings (key, value, description) "
                "VALUES ('firewall.enabled', 'false'::jsonb, :d)"),
        {"d": "Сетевая защита включена (правила nftables действуют)"},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'firewall.%'"))
    op.drop_index("uq_firewall_nets_cidr", table_name="firewall_nets")
    op.drop_index("uq_firewall_nets_name", table_name="firewall_nets")
    op.drop_table("firewall_nets")
