"""Контроль диска и автоочистка записей: настройки disk.*

Revision ID: 0023
Revises: 0022
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

SETTINGS = [
    ("disk.check_seconds", "300", "Как часто проверять свободное место, секунд (0 — не проверять)"),
    ("disk.warn_percent", "80", "Занято, % и больше: предупреждение в центре событий"),
    ("disk.critical_percent", "90", "Занято, % и больше: ошибка в центре событий"),
    ("disk.db_path", '"/var/lib/postgresql"', "Папка данных базы, раздел которой проверяется (пусто — не проверять)"),
    ("disk.autoclean_enabled", "true", "Удалять самые старые записи, когда раздел записей заполнен"),
    ("disk.autoclean_percent", "90", "Занято, % и больше: начать автоочистку записей"),
    ("disk.autoclean_target_percent", "80", "Чистить, пока занято больше этого, %"),
    ("disk.min_keep_days", "7", "Записи моложе этого срока, суток, автоочистка не трогает"),
]


def upgrade() -> None:
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'disk.%'")
