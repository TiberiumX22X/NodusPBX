"""Адрес выдачи настроек и справочника для телефонов

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES "
            "('provisioning.base_url', CAST('\"\"' AS jsonb), "
            "'Адрес веб-сервера для телефонов, например http://10.0.0.5:8080 "
            "(справочник на экране телефона)')"
        )
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'provisioning.base_url'")
