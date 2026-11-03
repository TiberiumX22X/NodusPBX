"""когда добавочный последний раз был в сети; пороги событий по телефонам

Revision ID: 0056
Revises: 0055
"""
import sqlalchemy as sa
from alembic import op

revision = '0056'
down_revision = '0055'
branch_labels = None
depends_on = None

SETTINGS = [
    ("monitoring.phone_offline_minutes", "480",
     "Событие, если телефон, который уже был в сети, не отвечает дольше, минут; 0 — не следить"),
    ("monitoring.phones_drop_percent", "30",
     "Событие, если за 5 минут пропала регистрация у такой доли телефонов, %; 0 — не следить"),
]


def upgrade() -> None:
    op.create_table(
        "phone_seen",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("extension_id", sa.BigInteger(),
                  sa.ForeignKey("extensions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("extension_id", name="uq_phone_seen_extension_id"),
    )
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key IN "
                                  "('monitoring.phone_offline_minutes', 'monitoring.phones_drop_percent')"))
    op.drop_table("phone_seen")
