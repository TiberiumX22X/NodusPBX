"""Имя звонящего: передача в P-Asserted-Identity (по умолчанию выключена)

Revision ID: 0060
Revises: 0059
"""
import sqlalchemy as sa
from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES "
            "('sip.send_pai', CAST('\"no\"' AS jsonb), "
            "'Передавать имя и номер звонящего ещё и в заголовке P-Asserted-Identity: no — только From, yes — и PAI')"
        )
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'sip.send_pai'")
