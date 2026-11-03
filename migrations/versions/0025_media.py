"""Музыка на удержании и системные сообщения

Revision ID: 0025
Revises: 0024
"""
import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

SETTINGS = [
    ("messages.invalid_number_sound_id", "0", "Голосовое сообщение «неверный номер» для своих абонентов (0 — стандартный сигнал)"),
    ("messages.busy_sound_id", "0", "Голосовое сообщение «номер занят» (0 — стандартный сигнал занято)"),
    ("messages.error_sound_id", "0", "Голосовое сообщение «ошибка набора» (запрет или сбой; 0 — стандартный сигнал)"),
]


def upgrade() -> None:
    op.create_table(
        "moh_tracks",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("sound_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["sound_id"], ["sound_files.id"],
                                name=op.f("fk_moh_tracks_sound_id_sound_files"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_moh_tracks")),
        sa.UniqueConstraint("sound_id", name=op.f("uq_moh_tracks_sound_id")),
    )
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'messages.%'")
    op.drop_table("moh_tracks")
