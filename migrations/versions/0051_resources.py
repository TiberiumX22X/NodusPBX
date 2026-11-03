"""замеры памяти и дескрипторов служб станции, пороги роста

Revision ID: 0051
Revises: 0050
"""
import sqlalchemy as sa
from alembic import op

revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None

SETTINGS = [
    ("resources.interval_seconds", "300", "Как часто замерять память служб, секунд; 0 — не замерять"),
    ("resources.keep_days", "14", "Сколько суток хранить замеры"),
    ("resources.rss_warn_mb", "1500", "Предупреждение, если служба заняла памяти больше, МБ"),
    ("resources.growth_mb_day", "300", "Предупреждение, если память растёт быстрее, МБ в сутки"),
    ("resources.fds_warn", "800", "Предупреждение, если у службы открыто файлов и соединений больше"),
]


def upgrade() -> None:
    op.create_table(
        "resource_samples",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("service", sa.String(32), nullable=False),
        sa.Column("rss_kb", sa.BigInteger(), nullable=False),
        sa.Column("fds", sa.Integer()),
        sa.Column("threads", sa.Integer()),
    )
    op.create_index("ix_resource_samples_service_ts", "resource_samples", ["service", "ts"])
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'resources.%'"))
    op.drop_index("ix_resource_samples_service_ts", table_name="resource_samples")
    op.drop_table("resource_samples")
