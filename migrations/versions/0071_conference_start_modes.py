"""Начальный микрофон групп, шаблонов и приглашений. Revision 0071 after 0070."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("conference_group_members", "conference_legs"):
        op.add_column(
            table,
            sa.Column(
                "start_muted", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
        )
    op.add_column(
        "conference_templates",
        sa.Column("muted_member_ids", JSONB(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    op.drop_column("conference_templates", "muted_member_ids")
    for table in ("conference_legs", "conference_group_members"):
        op.drop_column(table, "start_muted")
