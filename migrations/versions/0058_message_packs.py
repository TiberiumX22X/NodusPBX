"""Системные сообщения: звуки из языкового пакета

Revision ID: 0058
Revises: 0057
"""
import sqlalchemy as sa
from alembic import op

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

SETTINGS = [
    ("messages.invalid_number_pack", "Звук языкового пакета для «неверный номер» (имя без расширения; пусто — не задан)"),
    ("messages.busy_pack", "Звук языкового пакета для «номер занят» (пусто — не задан)"),
    ("messages.error_pack", "Звук языкового пакета для «ошибка набора» (пусто — не задан)"),
]


def upgrade() -> None:
    for key, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": '""', "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'messages.%\\_pack'")
