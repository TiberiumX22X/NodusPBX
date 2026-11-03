"""Вход в портал: блокировки, срок пароля, второй фактор, настройки политики

Revision ID: 0003
Revises: 0002
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SETTINGS = [
    ("auth.password_min_length", 12, "Минимальная длина пароля"),
    ("auth.password_max_age_days", 90, "Срок жизни пароля, суток (0 — без срока)"),
    ("auth.max_failed_attempts", 5, "Неудачных попыток до блокировки"),
    ("auth.lockout_minutes", 15, "Время блокировки после неудач, минут"),
    ("auth.session_ttl_minutes", 480, "Срок жизни сессии портала, минут"),
    (
        "auth.totp_required_roles",
        ["administrator"],
        "Роли, которым нужен двухфакторный вход",
    ),
    ("auth.totp_issuer", "NodusPBX", "Название в приложении-аутентификаторе"),
    ("auth.cookie_secure", True, "Отдавать cookie сессии только по HTTPS"),
]


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("failed_attempts", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column(
            "password_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "must_change_password", sa.Boolean(), server_default="false", nullable=False
        ),
    )
    op.add_column(
        "user_totp", sa.Column("last_used_step", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "sessions",
        sa.Column("mfa_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, description) "
                "VALUES (:k, CAST(:v AS jsonb), :d)"
            ),
            {"k": key, "v": json.dumps(value), "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'auth.%'")
    op.drop_column("sessions", "mfa_verified_at")
    op.drop_column("user_totp", "last_used_step")
    op.drop_column("users", "must_change_password")
    op.drop_column("users", "password_changed_at")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_attempts")
