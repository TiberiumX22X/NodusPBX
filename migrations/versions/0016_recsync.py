"""recordings sync setting

Revision ID: 0016
Revises: 0015
"""
import sqlalchemy as sa
from alembic import op

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES "
            "('recordings.sync_seconds', CAST('120' AS jsonb), "
            "'Как часто копировать записи на второй узел, секунд (0 — не копировать)')"
        )
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'recordings.sync_seconds'")
