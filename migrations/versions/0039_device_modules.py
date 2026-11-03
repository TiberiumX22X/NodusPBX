"""модули расширения у телефона

Revision ID: 0039
Revises: 0038
"""
import sqlalchemy as sa
from alembic import op

revision = '0039'
down_revision = '0038'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("modules", sa.Integer(), nullable=False,
                                       server_default="0"))
    op.create_check_constraint("ck_devices_modules", "devices", "modules BETWEEN 0 AND 4")


def downgrade() -> None:
    op.drop_constraint("ck_devices_modules", "devices", type_="check")
    op.drop_column("devices", "modules")
