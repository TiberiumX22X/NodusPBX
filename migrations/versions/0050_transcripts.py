"""расшифровка записей разговоров в текст: таблица и настройки

Revision ID: 0050
Revises: 0049
"""
import sqlalchemy as sa
from alembic import op

revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None

SETTINGS = [
    ("transcribe.enabled", "false", "Расшифровывать записи разговоров в текст (офлайн, на станции)"),
    ("transcribe.min_seconds", "15", "Не расшифровывать разговоры короче, секунд"),
    ("transcribe.dir", '"/var/lib/nodus/stt"', "Папка языковой модели распознавания речи"),
    ("transcribe.days_back", "7", "Брать в расшифровку записи не старше, суток"),
]


def upgrade() -> None:
    op.create_table(
        "transcripts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("recording_id", sa.BigInteger(),
                  sa.ForeignKey("recordings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="done"),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("status IN ('done', 'failed')", name="ck_transcripts_status"),
    )
    op.create_index("uq_transcripts_recording", "transcripts", ["recording_id"], unique=True)
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'transcribe.%'"))
    op.drop_index("uq_transcripts_recording", table_name="transcripts")
    op.drop_table("transcripts")
