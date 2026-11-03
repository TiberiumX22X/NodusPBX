"""Колонка reason_paused в queue_members: её требует Asterisk 22 в realtime-таблице участников очереди

Revision ID: 0034
Revises: 0033
"""
import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("queue_members", sa.Column("reason_paused", sa.String(length=80), nullable=True))


def downgrade() -> None:
    op.drop_column("queue_members", "reason_paused")
