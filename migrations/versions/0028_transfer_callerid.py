"""CallerID при переводе вызова

Revision ID: 0028
Revises: 0027
"""
import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
        {"k": "transfer.callerid_mode", "v": '"original"',
         "d": "Какой номер видит тот, кому переводят вызов вслепую: original — звонившего, transferrer — переводящего"},
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'transfer.callerid_mode'")
