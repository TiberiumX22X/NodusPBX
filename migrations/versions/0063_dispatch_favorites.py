"""Избранные добавочные диспетчера

Revision ID: 0063
Revises: 0062
"""

import sqlalchemy as sa
from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "dispatch_favorites",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.String(length=32), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name=op.f("fk_dispatch_favorites_user_id_users"), ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dispatch_favorites")),
    )
    op.create_index(
        "uq_dispatch_favorites_user_number", "dispatch_favorites", ["user_id", "number"], unique=True
    )


def downgrade() -> None:
    op.drop_table("dispatch_favorites")
