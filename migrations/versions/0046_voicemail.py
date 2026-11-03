"""голосовая почта: ящики, сообщения, настройки, право

Revision ID: 0046
Revises: 0045
"""
import sqlalchemy as sa
from alembic import op

revision = '0046'
down_revision = '0045'
branch_labels = None
depends_on = None

SETTINGS = [
    ("voicemail.dir", '"/var/lib/nodus/voicemail"', "Папка голосовых сообщений"),
    ("voicemail.keep_days", "30", "Сколько дней хранить голосовые сообщения"),
    ("voicemail.max_seconds", "120", "Предельная длительность голосового сообщения, секунд"),
]


def upgrade() -> None:
    op.create_table(
        "voicemail_boxes",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("extension_id", sa.BigInteger(),
                  sa.ForeignKey("extensions.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("email", sa.String(255)),
        sa.Column("attach", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("greeting_sound_id", sa.BigInteger(),
                  sa.ForeignKey("sound_files.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
    )
    op.create_table(
        "voicemail_messages",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("extension_id", sa.BigInteger(),
                  sa.ForeignKey("extensions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("caller", sa.String(64), nullable=False, server_default=""),
        sa.Column("caller_name", sa.String(128), nullable=False, server_default=""),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("listened_at", sa.DateTime(timezone=True)),
        sa.Column("emailed_at", sa.DateTime(timezone=True)),
        sa.Column("email_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("email_error", sa.Text()),
    )
    op.create_index("ix_voicemail_messages_ext", "voicemail_messages",
                    ["extension_id", "created_at"])
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )
    bind.execute(sa.text(
        "INSERT INTO permissions (code, description) VALUES "
        "('voicemail.listen', 'Голосовая почта: прослушивание и удаление сообщений')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code = 'voicemail.listen'"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = 'voicemail.listen')"))
    bind.execute(sa.text("DELETE FROM permissions WHERE code = 'voicemail.listen'"))
    bind.execute(sa.text("DELETE FROM settings WHERE key LIKE 'voicemail.%'"))
    op.drop_index("ix_voicemail_messages_ext", table_name="voicemail_messages")
    op.drop_table("voicemail_messages")
    op.drop_table("voicemail_boxes")
