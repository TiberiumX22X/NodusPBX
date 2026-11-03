"""Название станции

Revision ID: 0005
Revises: 0004
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"
        ),
        {"k": "station.name", "v": json.dumps("NodusPBX"), "d": "Название станции"},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key = 'station.name'"))
