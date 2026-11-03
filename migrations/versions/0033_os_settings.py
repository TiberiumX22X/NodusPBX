"""Настройки ОС из портала: время на подтверждение сетевого изменения

Revision ID: 0033
Revises: 0032
"""
import sqlalchemy as sa
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
        {"k": "os.rollback_seconds", "v": "120",
         "d": "Секунд на подтверждение смены IP из портала; без подтверждения сеть возвращается"},
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'os.rollback_seconds'")
