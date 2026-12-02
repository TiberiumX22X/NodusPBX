"""Назначения звуков и realtime-подсказки очередей."""

import sqlalchemy as sa
from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None
COLUMNS = (
    "youarenext",
    "thereare",
    "callswaiting",
    "holdtime",
    "minutes",
    "minute",
    "seconds",
    "thankyou",
    "callerannounce",
)


def upgrade():
    op.execute(
        "INSERT INTO settings (key,value,description) VALUES ('sounds.assignments','{}'::jsonb,'Назначения звуков событий')"
    )
    op.execute(
        "INSERT INTO settings (key,value,description) VALUES ('sounds.periodic_seconds','60'::jsonb,'Интервал периодических сообщений очереди')"
    )
    op.add_column(
        "queues", sa.Column("periodic_announce", sa.String(512), nullable=True)
    )
    op.add_column(
        "queues", sa.Column("periodic_announce_frequency", sa.Integer(), nullable=True)
    )
    for name in COLUMNS:
        op.add_column(
            "queues", sa.Column("queue_" + name, sa.String(512), nullable=True)
        )


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM jsonb_each_text((SELECT value FROM settings WHERE key='sounds.assignments')) AS e WHERE e.value <> '')"
        )
    ):
        raise RuntimeError("Сначала сбросьте назначения звуков")
    for name in COLUMNS:
        op.drop_column("queues", "queue_" + name)
    op.drop_column("queues", "periodic_announce_frequency")
    op.drop_column("queues", "periodic_announce")
    op.execute(
        "DELETE FROM settings WHERE key IN ('sounds.assignments','sounds.periodic_seconds')"
    )
