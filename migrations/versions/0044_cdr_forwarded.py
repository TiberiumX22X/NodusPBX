"""звонок, ушедший по переадресации на внешний номер

Revision ID: 0044
Revises: 0043
"""
import sqlalchemy as sa
from alembic import op

revision = '0044'
down_revision = '0043'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cdr", sa.Column("forwarded_to", sa.String(64)))
    op.add_column("cdr", sa.Column("forwarded_by", sa.String(64)))
    op.add_column("cdr", sa.Column("forwarded_sure", sa.Boolean(), nullable=False,
                                   server_default="false"))


def downgrade() -> None:
    op.drop_column("cdr", "forwarded_sure")
    op.drop_column("cdr", "forwarded_by")
    op.drop_column("cdr", "forwarded_to")
