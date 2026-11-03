"""Номерной план: направления набора, профили прав, правила; профиль у номера и группы

Revision ID: 0004
Revises: 0003
"""


import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _audit_cols():
    return [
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
    ]


def upgrade() -> None:
    op.create_table(
        "dial_directions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), server_default="prefix", nullable=False),
        sa.Column("prefixes", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        *_audit_cols(),
        sa.CheckConstraint(
            "kind IN ('internal', 'prefix')", name=op.f("ck_dial_directions_kind")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_dial_directions_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dial_directions")),
        sa.UniqueConstraint("name", name=op.f("uq_dial_directions_name")),
    )
    op.create_table(
        "dial_profiles",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("max_call_seconds", sa.Integer(), nullable=True),
        *_audit_cols(),
        sa.CheckConstraint(
            "max_call_seconds IS NULL OR max_call_seconds > 0",
            name=op.f("ck_dial_profiles_max_call"),
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_dial_profiles_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dial_profiles")),
        sa.UniqueConstraint("name", name=op.f("uq_dial_profiles_name")),
    )
    op.create_table(
        "dial_rules",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("profile_id", sa.BigInteger(), nullable=True),
        sa.Column("direction_id", sa.BigInteger(), nullable=True),
        sa.Column("pattern", sa.String(32), nullable=True),
        sa.Column("allow", sa.Boolean(), nullable=False),
        *_audit_cols(),
        sa.CheckConstraint(
            "(direction_id IS NOT NULL AND pattern IS NULL AND profile_id IS NOT NULL)"
            " OR (direction_id IS NULL AND pattern IS NOT NULL)",
            name=op.f("ck_dial_rules_shape"),
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["dial_profiles.id"],
            name=op.f("fk_dial_rules_profile_id_dial_profiles"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["direction_id"],
            ["dial_directions.id"],
            name=op.f("fk_dial_rules_direction_id_dial_directions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_dial_rules_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dial_rules")),
        sa.UniqueConstraint(
            "profile_id", "direction_id", name=op.f("uq_dial_rules_profile_id")
        ),
    )
    op.create_index(
        "uq_dial_rules_exception_profile",
        "dial_rules",
        ["profile_id", "pattern"],
        unique=True,
        postgresql_where=sa.text("direction_id IS NULL AND profile_id IS NOT NULL"),
    )
    op.create_index(
        "uq_dial_rules_exception_global",
        "dial_rules",
        ["pattern"],
        unique=True,
        postgresql_where=sa.text("direction_id IS NULL AND profile_id IS NULL"),
    )

    op.drop_column("extensions", "dial_level")
    op.add_column("extensions", sa.Column("profile_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_extensions_profile_id_dial_profiles"),
        "extensions",
        "dial_profiles",
        ["profile_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.add_column("groups", sa.Column("profile_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_groups_profile_id_dial_profiles"),
        "groups",
        "dial_profiles",
        ["profile_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # стартовые направления без префиксов: префиксы станции задаёт администратор
    directions = sa.table(
        "dial_directions", sa.column("name"), sa.column("kind"), sa.column("sort_order")
    )
    op.bulk_insert(
        directions,
        [
            {"name": "Внутренние", "kind": "internal", "sort_order": 1},
            {"name": "Город", "kind": "prefix", "sort_order": 2},
            {"name": "Межгород", "kind": "prefix", "sort_order": 3},
            {"name": "Международные", "kind": "prefix", "sort_order": 4},
        ],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_groups_profile_id_dial_profiles"), "groups", type_="foreignkey"
    )
    op.drop_column("groups", "profile_id")
    op.drop_constraint(
        op.f("fk_extensions_profile_id_dial_profiles"), "extensions", type_="foreignkey"
    )
    op.drop_column("extensions", "profile_id")
    op.add_column(
        "extensions",
        sa.Column("dial_level", sa.Integer(), server_default="0", nullable=False),
    )
    op.drop_index("uq_dial_rules_exception_global", table_name="dial_rules")
    op.drop_index("uq_dial_rules_exception_profile", table_name="dial_rules")
    op.drop_table("dial_rules")
    op.drop_table("dial_profiles")
    op.drop_table("dial_directions")
