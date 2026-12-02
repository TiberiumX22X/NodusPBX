"""Шаблоны конференций, расписание и история. Revision 0070, after 0069."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conference_templates",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column(
            "room_id",
            sa.BigInteger(),
            sa.ForeignKey("conference_rooms.id", ondelete="SET NULL"),
        ),
        sa.Column("member_ids", postgresql.JSONB(), nullable=False),
    )
    op.create_table(
        "conference_schedules",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "template_id",
            sa.BigInteger(),
            sa.ForeignKey("conference_templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recurrence", sa.String(16), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("last_note", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_conference_schedules_due",
        "conference_schedules",
        ["enabled", "next_run_at"],
    )
    op.create_table(
        "conference_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "room_id",
            sa.BigInteger(),
            sa.ForeignKey("conference_rooms.id", ondelete="SET NULL"),
        ),
        sa.Column("room_number", sa.String(32), nullable=False),
        sa.Column("room_name", sa.String(128), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
    )
    op.create_index("ix_conference_runs_started", "conference_runs", ["started_at"])
    op.create_table(
        "conference_legs",
        sa.Column(
            "cdr_id",
            sa.BigInteger(),
            sa.ForeignKey("cdr.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "run_id",
            sa.BigInteger(),
            sa.ForeignKey("conference_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.create_index("ix_conference_legs_run_id", "conference_legs", ["run_id"])


def downgrade() -> None:
    op.drop_table("conference_legs")
    op.drop_table("conference_runs")
    op.drop_table("conference_schedules")
    op.drop_table("conference_templates")
