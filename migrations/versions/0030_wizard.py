"""Мастер первоначальной настройки

Revision ID: 0030
Revises: 0029
"""
import sqlalchemy as sa
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

SETTINGS = [
    ("wizard.completed", "false", "Мастер первоначальной настройки пройден (служебное, не править)"),
    ("wizard.token_hash", '""', "Хэш ключа установки (служебное, не править)"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )
    # станция, где администратор уже есть (обновление), в мастер не попадает
    if bind.execute(sa.text("SELECT count(*) FROM users")).scalar():
        bind.execute(sa.text("UPDATE settings SET value = 'true'::jsonb WHERE key = 'wizard.completed'"))


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'wizard.%'")
