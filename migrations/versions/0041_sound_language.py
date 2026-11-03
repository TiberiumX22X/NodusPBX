"""язык голосовых подсказок станции

Revision ID: 0041
Revises: 0040
"""
import sqlalchemy as sa
from alembic import op

revision = '0041'
down_revision = '0040'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text(
        "INSERT INTO settings (key, value, description) VALUES "
        "('sounds.language', CAST('\"\"' AS jsonb), "
        "'Язык голосовых подсказок Asterisk (пусто — встроенные, ru — загруженный пакет)')"
    ))


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key = 'sounds.language'"))
