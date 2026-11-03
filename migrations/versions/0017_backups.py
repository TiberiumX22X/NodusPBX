"""backup settings

Revision ID: 0017
Revises: 0016
"""
import sqlalchemy as sa
from alembic import op

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

SETTINGS = [
    ("backup.enabled", "true", "Делать резервные копии каждые сутки"),
    ("backup.dir", '"/var/lib/nodus/backups"', "Папка резервных копий на узле"),
    ("backup.hour", "3", "Час суток (по времени станции), когда делается копия"),
    ("backup.keep_days", "14", "Сколько суток хранить автоматические копии"),
]


def upgrade() -> None:
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'backup.%'")
