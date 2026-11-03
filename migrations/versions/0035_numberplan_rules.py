"""Антифрод: реестр плана нумерации, правила «несуществующий номер» и «волна»

Revision ID: 0035
Revises: 0034
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

RULES = [
    (
        "bad_number",
        "Несуществующий номер: код вне плана нумерации",
        None,
        None,
        {"foreign_policy": "pass"},
        7,
    ),
    (
        "wave",
        "Волна: много разных звонящих на разные добавочные",
        600,
        15,
        {"min_callees": 10, "reject": False},
        8,
    ),
]


def upgrade() -> None:
    op.create_table(
        "numberplan_ranges",
        sa.Column("code", sa.String(length=3), nullable=False),
        sa.Column("lo", sa.Integer(), nullable=False),
        sa.Column("hi", sa.Integer(), nullable=False),
        sa.Column("operator", sa.String(length=255), nullable=True),
        sa.Column("region", sa.String(length=255), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_numberplan_ranges")),
    )
    op.create_index("ix_numberplan_ranges_code_lo", "numberplan_ranges", ["code", "lo"])
    bind = op.get_bind()
    for code, title, window, threshold, params, order in RULES:
        bind.execute(
            sa.text(
                "INSERT INTO fraud_rules (code, title, window_seconds, threshold, params,"
                " sort_order) VALUES (:c, :t, :w, :th, CAST(:p AS jsonb), :o)"
            ),
            {
                "c": code,
                "t": title,
                "w": window,
                "th": threshold,
                "p": json.dumps(params),
                "o": order,
            },
        )
    bind.execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"
        ),
        {
            "k": "antifraud.numberplan_loaded_at",
            "v": json.dumps(""),
            "d": "Когда загружен реестр плана нумерации (ISO, UTC); пусто — только встроенные коды",
        },
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'antifraud.numberplan_loaded_at'")
    op.execute("DELETE FROM fraud_rules WHERE code IN ('bad_number', 'wave')")
    op.drop_index("ix_numberplan_ranges_code_lo", table_name="numberplan_ranges")
    op.drop_table("numberplan_ranges")
