"""журнал очередей Asterisk (queue_log), отчёты по очередям, webhook событий звонков

Revision ID: 0047
Revises: 0046
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = '0047'
down_revision = '0046'
branch_labels = None
depends_on = None

SETTINGS = [
    ("queues.sla_seconds", "20", "Уровень сервиса очередей: ответить за столько секунд"),
    ("queues.report_email", '""', "Кому раз в неделю слать отчёт по очередям (адреса через запятую)"),
    ("queues.report_last", '""', "Служебная: за какую неделю отчёт уже отправлен"),
]


def upgrade() -> None:
    op.create_table(
        "queue_log",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("time", sa.String(26)),
        sa.Column("callid", sa.String(80)),
        sa.Column("queuename", sa.String(80)),
        sa.Column("agent", sa.String(80)),
        sa.Column("event", sa.String(32)),
        sa.Column("data1", sa.String(100)),
        sa.Column("data2", sa.String(100)),
        sa.Column("data3", sa.String(100)),
        sa.Column("data4", sa.String(100)),
        sa.Column("data5", sa.String(100)),
    )
    op.create_index("ix_queue_log_queue_ts", "queue_log", ["queuename", "ts"])
    op.create_table(
        "call_webhooks",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("secret_encrypted", sa.Text()),
        sa.Column("events", JSONB(), nullable=False,
                  server_default='["started", "answered", "ended"]'),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("last_ok_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
    )
    op.create_index("uq_call_webhooks_name", "call_webhooks", ["name"], unique=True)
    op.create_table(
        "webhook_outbox",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("hook_id", sa.BigInteger(),
                  sa.ForeignKey("call_webhooks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String(32), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_webhook_outbox_pending", "webhook_outbox", ["id"],
                    postgresql_where=sa.text("delivered_at IS NULL"))
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'queues.%' "
                                  "AND key IN ('queues.sla_seconds','queues.report_email',"
                                  "'queues.report_last')"))
    op.drop_index("ix_webhook_outbox_pending", table_name="webhook_outbox")
    op.drop_table("webhook_outbox")
    op.drop_index("uq_call_webhooks_name", table_name="call_webhooks")
    op.drop_table("call_webhooks")
    op.drop_index("ix_queue_log_queue_ts", table_name="queue_log")
    op.drop_table("queue_log")
