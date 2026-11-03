"""качество связи: показатели RTCP в журнале звонков, пороги

Revision ID: 0048
Revises: 0047
"""
import sqlalchemy as sa
from alembic import op

revision = '0048'
down_revision = '0047'
branch_labels = None
depends_on = None

SETTINGS = [
    ("quality.loss_pct", "2", "Качество связи: потери пакетов выше, % — плохой звонок"),
    ("quality.jitter_ms", "30", "Качество связи: джиттер выше, мс — плохой звонок"),
    ("quality.rtt_ms", "300", "Качество связи: задержка туда-обратно выше, мс — плохой звонок"),
]


def upgrade() -> None:
    for col in ("qos_loss", "qos_rloss", "qos_jitter", "qos_rtt"):
        op.add_column("cdr", sa.Column(col, sa.Float()))
    op.add_column("cdr", sa.Column("qos_packets", sa.Integer()))
    op.create_index("ix_cdr_qos", "cdr", ["started_at"],
                    postgresql_where=sa.text("qos_packets IS NOT NULL"))
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'quality.%'"))
    op.drop_index("ix_cdr_qos", table_name="cdr")
    for col in ("qos_packets", "qos_rtt", "qos_jitter", "qos_rloss", "qos_loss"):
        op.drop_column("cdr", col)
