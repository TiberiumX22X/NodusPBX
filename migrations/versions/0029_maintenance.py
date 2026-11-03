"""Обслуживание: журнал Asterisk, трассировка SIP

Revision ID: 0029
Revises: 0028
"""
import sqlalchemy as sa
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

SETTINGS = [
    ("maintenance.asterisk_log", '"/var/log/asterisk/full"', "Файл журнала Asterisk, который показывает раздел «Обслуживание»"),
    ("maintenance.trace_max_minutes", "30", "Самое долгое время одной трассировки SIP, мин"),
    ("maintenance.sip_trace", "{}", "Состояние трассировки SIP (служебное, не править)"),
]


def upgrade() -> None:
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'maintenance.%'")
