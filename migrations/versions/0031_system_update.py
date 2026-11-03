"""Обновление и восстановление из портала

Revision ID: 0031
Revises: 0030
"""
import sqlalchemy as sa
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

SETTINGS = [
    ("update.max_upload_mb", "512", "Самый большой файл обновления или копии, который принимает портал, МБ"),
]


def upgrade() -> None:
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'update.max_upload_mb'")
