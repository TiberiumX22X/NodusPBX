"""защита SIP от подбора паролей: блокировки адресов, настройки

Revision ID: 0049
Revises: 0048
"""
import sqlalchemy as sa
from alembic import op

revision = '0049'
down_revision = '0048'
branch_labels = None
depends_on = None

SETTINGS = [
    ("sipguard.mode", '"block"', "Защита SIP от подбора пароля: block, watch или off"),
    ("sipguard.max_failures", "10", "Сколько неудачных входов с одного адреса считать подбором"),
    ("sipguard.window_seconds", "300", "За какое время считать неудачные входы, секунд"),
    ("sipguard.ban_minutes", "60", "На сколько минут блокировать адрес; 0 — навсегда"),
    ("sipguard.whitelist", "[]", "Адреса и сети, которые не блокируются никогда"),
]


def upgrade() -> None:
    op.create_table(
        "sip_bans",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("ip", sa.String(64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("source", sa.String(8), nullable=False, server_default="auto"),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_account", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("until", sa.DateTime(timezone=True)),
        sa.CheckConstraint("source IN ('auto', 'manual')", name="ck_sip_bans_source"),
    )
    op.create_index("uq_sip_bans_ip", "sip_bans", ["ip"], unique=True)
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'sipguard.%'"))
    op.drop_index("uq_sip_bans_ip", table_name="sip_bans")
    op.drop_table("sip_bans")
