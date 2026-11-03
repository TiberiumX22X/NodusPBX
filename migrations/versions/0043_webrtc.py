"""софтфон в браузере: признак WebRTC у добавочного

Revision ID: 0043
Revises: 0042
"""
import sqlalchemy as sa
from alembic import op

revision = '0043'
down_revision = '0042'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("extensions", sa.Column("webrtc", sa.Boolean(), nullable=False,
                                          server_default="false"))


def downgrade() -> None:
    op.drop_column("extensions", "webrtc")
