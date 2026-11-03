"""Антифрод: правило «частые исходящие за рубеж и на платные номера»

Revision ID: 0062
Revises: 0061
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO fraud_rules (code, title, window_seconds, threshold, params, sort_order)"
            " VALUES ('out_burst', :t, 3600, 5, CAST(:p AS jsonb), 9)"
        ),
        {
            "t": "Исходящие: частые звонки за рубеж и на платные номера",
            "p": json.dumps({"scope": "intl_premium", "exempt": []}),
        },
    )


def downgrade() -> None:
    op.execute("DELETE FROM fraud_rules WHERE code = 'out_burst'")
