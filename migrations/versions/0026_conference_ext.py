"""Конференции: модераторы, PIN модератора, запись, группы участников

Revision ID: 0026
Revises: 0025
"""
import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conference_rooms", sa.Column("moderator_pin", sa.String(16), nullable=True))
    op.add_column(
        "conference_rooms",
        sa.Column("record", sa.Boolean(), server_default="false", nullable=False),
    )
    op.create_table(
        "conference_moderators",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("room_id", sa.BigInteger(), nullable=False),
        sa.Column("extension_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["room_id"], ["conference_rooms.id"],
                                name=op.f("fk_conference_moderators_room_id_conference_rooms"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extension_id"], ["extensions.id"],
                                name=op.f("fk_conference_moderators_extension_id_extensions"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conference_moderators")),
        sa.UniqueConstraint("room_id", "extension_id",
                            name=op.f("uq_conference_moderators_room_id")),
    )
    op.create_table(
        "conference_groups",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conference_groups")),
        sa.UniqueConstraint("name", name=op.f("uq_conference_groups_name")),
    )
    op.create_table(
        "conference_group_members",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("group_id", sa.BigInteger(), nullable=False),
        sa.Column("extension_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["conference_groups.id"],
                                name=op.f("fk_conference_group_members_group_id_conference_groups"),
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["extension_id"], ["extensions.id"],
                                name=op.f("fk_conference_group_members_extension_id_extensions"),
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conference_group_members")),
        sa.UniqueConstraint("group_id", "extension_id",
                            name=op.f("uq_conference_group_members_group_id")),
    )


def downgrade() -> None:
    op.drop_table("conference_group_members")
    op.drop_table("conference_groups")
    op.drop_table("conference_moderators")
    op.drop_column("conference_rooms", "record")
    op.drop_column("conference_rooms", "moderator_pin")
