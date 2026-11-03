"""Транки, входящие и исходящие маршруты

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-03 22:12:56.588121
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trunks",
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("port", sa.Integer(), server_default="5060", nullable=False),
        sa.Column(
            "transport", sa.String(length=8), server_default="udp", nullable=False
        ),
        sa.Column(
            "codecs",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("max_channels", sa.Integer(), server_default="30", nullable=False),
        sa.Column("auth_user", sa.String(length=128), nullable=True),
        sa.Column("auth_password_encrypted", sa.Text(), nullable=True),
        sa.Column("register", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("last_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_check_ok", sa.Boolean(), nullable=True),
        sa.Column("last_check_note", sa.String(length=255), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "transport IN ('udp', 'tcp', 'tls')", name=op.f("ck_trunks_transport")
        ),
        sa.CheckConstraint("max_channels >= 1", name=op.f("ck_trunks_max_channels")),
        sa.CheckConstraint("port BETWEEN 1 AND 65535", name=op.f("ck_trunks_port")),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_trunks_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trunks")),
    )
    op.create_index(
        "uq_trunks_name_alive",
        "trunks",
        ["name"],
        unique=True,
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.create_table(
        "outbound_routes",
        sa.Column("prefix", sa.String(length=32), nullable=False),
        sa.Column("strip_digits", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "add_prefix", sa.String(length=32), server_default="", nullable=False
        ),
        sa.Column("trunk_id", sa.BigInteger(), nullable=False),
        sa.Column("backup_trunk_id", sa.BigInteger(), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "strip_digits >= 0", name=op.f("ck_outbound_routes_strip_digits")
        ),
        sa.ForeignKeyConstraint(
            ["backup_trunk_id"],
            ["trunks.id"],
            name=op.f("fk_outbound_routes_backup_trunk_id_trunks"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["trunk_id"],
            ["trunks.id"],
            name=op.f("fk_outbound_routes_trunk_id_trunks"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_outbound_routes_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbound_routes")),
    )
    op.create_index(
        "uq_outbound_routes_prefix", "outbound_routes", ["prefix"], unique=True
    )
    op.create_table(
        "inbound_routes",
        sa.Column("position", sa.Integer(), server_default="0", nullable=False),
        sa.Column("pattern", sa.String(length=32), nullable=False),
        sa.Column("trunk_id", sa.BigInteger(), nullable=True),
        sa.Column("dest_type", sa.String(length=16), nullable=False),
        sa.Column("extension_id", sa.BigInteger(), nullable=True),
        sa.Column("group_id", sa.BigInteger(), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint(
            "(dest_type = 'extension' AND extension_id IS NOT NULL AND group_id IS NULL) OR (dest_type = 'group' AND group_id IS NOT NULL AND extension_id IS NULL)",
            name=op.f("ck_inbound_routes_dest_target"),
        ),
        sa.CheckConstraint(
            "dest_type IN ('extension', 'group')",
            name=op.f("ck_inbound_routes_dest_type"),
        ),
        sa.ForeignKeyConstraint(
            ["extension_id"],
            ["extensions.id"],
            name=op.f("fk_inbound_routes_extension_id_extensions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["group_id"],
            ["groups.id"],
            name=op.f("fk_inbound_routes_group_id_groups"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["trunk_id"],
            ["trunks.id"],
            name=op.f("fk_inbound_routes_trunk_id_trunks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_inbound_routes_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inbound_routes")),
    )


def downgrade() -> None:
    op.drop_table("inbound_routes")
    op.drop_index("uq_outbound_routes_prefix", table_name="outbound_routes")
    op.drop_table("outbound_routes")
    op.drop_index(
        "uq_trunks_name_alive",
        table_name="trunks",
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.drop_table("trunks")
