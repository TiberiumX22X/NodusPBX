"""Политика записи: режимы для внутренних и внешних звонков и список добавочных и линий

Revision ID: 0024
Revises: 0023
"""
import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

SETTINGS = [
    ("recordings.internal_mode", '"all"',
     "Внутренние звонки: all — все, none — не писать, selected — только с добавочными из списка, except — все, кроме добавочных из списка"),
    ("recordings.external_mode", '"all"',
     "Внешние звонки (через линии): all, none, selected — линии или добавочные из списка, except — все, кроме них"),
]


def upgrade() -> None:
    op.create_table(
        "recording_targets",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("extension_id", sa.BigInteger(), nullable=True),
        sa.Column("trunk_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "(extension_id IS NOT NULL) <> (trunk_id IS NOT NULL)", name=op.f("ck_recording_targets_one_target")
        ),
        sa.ForeignKeyConstraint(["extension_id"], ["extensions.id"],
                                name=op.f("fk_recording_targets_extension_id_extensions"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trunk_id"], ["trunks.id"],
                                name=op.f("fk_recording_targets_trunk_id_trunks"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recording_targets")),
    )
    op.create_index("uq_recording_targets_extension", "recording_targets", ["extension_id"], unique=True,
                    postgresql_where=sa.text("extension_id IS NOT NULL"))
    op.create_index("uq_recording_targets_trunk", "recording_targets", ["trunk_id"], unique=True,
                    postgresql_where=sa.text("trunk_id IS NOT NULL"))
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key IN ('recordings.internal_mode', 'recordings.external_mode')")
    op.drop_index("uq_recording_targets_trunk", table_name="recording_targets")
    op.drop_index("uq_recording_targets_extension", table_name="recording_targets")
    op.drop_table("recording_targets")
