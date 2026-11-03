"""Музыка на удержании: звуки из языкового пакета

Revision ID: 0059
Revises: 0058
"""
import sqlalchemy as sa
from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES "
            "('moh.pack_tracks', CAST('[]' AS jsonb), "
            "'Звуки языкового пакета в музыке на удержании (имена без расширения, после своих файлов)')"
        )
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'moh.pack_tracks'")
