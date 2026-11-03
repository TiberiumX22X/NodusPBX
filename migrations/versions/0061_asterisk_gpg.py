"""Ключ подписи GPG для архивов Asterisk (вносит владелец в портале)

Revision ID: 0061
Revises: 0060
"""
import sqlalchemy as sa
from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    conn.execute(
        sa.text(
            "INSERT INTO settings (key, value, description) VALUES "
            "('asterisk.gpg_key', CAST('\"\"' AS jsonb), "
            "'Открытый ключ GPG разработчиков Asterisk: если задан, архив версии без верной подписи не принимается'), "
            "('asterisk.gpg_fingerprint', CAST('\"\"' AS jsonb), "
            "'Отпечаток ключа подписи Asterisk (40 символов), взятый из доверенного источника')"
        )
    )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key IN ('asterisk.gpg_key', 'asterisk.gpg_fingerprint')")
