"""расшифровка: ручная очередь, состояние службы, перезагрузка модели

Revision ID: 0055
Revises: 0054
"""
import sqlalchemy as sa
from alembic import op

revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None

SETTINGS = [
    ("transcribe.state", "{}", "Состояние службы расшифровки (служебное): последний цикл и результат"),
    ("transcribe.reload_at", '""', "Метка запроса перезагрузки модели (служебное)"),
]


def upgrade() -> None:
    op.drop_constraint("ck_transcripts_status", "transcripts", type_="check")
    op.create_check_constraint(
        "ck_transcripts_status", "transcripts", "status IN ('queued', 'done', 'failed')")
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM transcripts WHERE status = 'queued'"))
    bind.execute(sa.text("DELETE FROM settings WHERE key IN ('transcribe.state', 'transcribe.reload_at')"))
    op.drop_constraint("ck_transcripts_status", "transcripts", type_="check")
    op.create_check_constraint("ck_transcripts_status", "transcripts", "status IN ('done', 'failed')")
