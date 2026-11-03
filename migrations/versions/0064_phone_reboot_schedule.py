"""Перезагрузка телефонов: пачки и расписание

Revision ID: 0064
Revises: 0063
"""

import sqlalchemy as sa
from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None

SETTINGS = [
    ("provisioning.reboot_batch_size", "5", "Сколько телефонов перезагружать за раз"),
    ("provisioning.reboot_schedule_enabled", "false", "Перезагружать телефоны по расписанию"),
    ("provisioning.reboot_days", '["вс"]', "Дни недели перезагрузки телефонов по расписанию"),
    ("provisioning.reboot_time", '"03:00"', "Время перезагрузки телефонов по расписанию (ЧЧ:ММ)"),
    ("provisioning.reboot_last_run", '""', "Дата последней перезагрузки по расписанию (служебное)"),
]


def upgrade() -> None:
    conn = op.get_bind()
    for key, value, descr in SETTINGS:
        conn.execute(
            sa.text(
                "INSERT INTO settings (key, value, description)"
                " VALUES (:k, CAST(:v AS jsonb), :d) ON CONFLICT (key) DO NOTHING"
            ),
            {"k": key, "v": value, "d": descr},
        )
    conn.execute(
        sa.text("UPDATE settings SET description = :d WHERE key = 'provisioning.reboot_pause_seconds'"),
        {"d": "Пауза между пачками при перезагрузке телефонов, секунд"},
    )


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _ in SETTINGS)
    op.execute(f"DELETE FROM settings WHERE key IN ({keys})")
