"""Archive obsolete models while preserving deleted device references."""

import sqlalchemy as sa
from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "phone_models",
        sa.Column(
            "is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "phone_models",
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.drop_constraint("uq_phone_models_name", "phone_models", type_="unique")
    op.create_index(
        "uq_phone_models_name_alive",
        "phone_models",
        ["name"],
        unique=True,
        postgresql_where=sa.text("NOT is_deleted"),
    )


def downgrade():
    # Archived duplicate names cannot share the old global unique constraint.
    op.execute(
        "UPDATE phone_models SET name = left(name, 90) || ' [archive ' || id || ']' WHERE is_deleted"
    )
    op.drop_index("uq_phone_models_name_alive", table_name="phone_models")
    op.create_unique_constraint("uq_phone_models_name", "phone_models", ["name"])
    op.drop_column("phone_models", "deleted_at")
    op.drop_column("phone_models", "is_deleted")
