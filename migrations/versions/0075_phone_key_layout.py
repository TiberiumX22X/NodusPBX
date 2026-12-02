"""Модельная раскладка клавиш: страницы панелей Fanvil."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "phone_models",
        sa.Column(
            "key_layout",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade():
    op.drop_column("phone_models", "key_layout")
