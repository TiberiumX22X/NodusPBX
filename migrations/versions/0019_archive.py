"""external archive of recordings

Revision ID: 0019
Revises: 0018
"""
import sqlalchemy as sa
from alembic import op

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None

SETTINGS = [
    ("archive.enabled", "false", "Копировать записи и копии во внешнее хранилище"),
    ("archive.mode", '"path"', "Способ: path — смонтированная папка, rsync — сервер rsync"),
    ("archive.path", '""', "Папка внешнего хранилища (должна быть смонтирована)"),
    ("archive.host", '""', "Адрес сервера rsync (например, NAS)"),
    ("archive.module", '""', "Имя модуля rsync на сервере"),
    ("archive.user", '""', "Пользователь rsync (пароль: NODUS_ARCHIVE_PASSWORD в nodus.env)"),
    ("archive.sync_seconds", "300", "Как часто отправлять новое в архив, секунд"),
]


def upgrade() -> None:
    op.add_column('recordings', sa.Column('archive_status', sa.String(length=16),
                                          server_default='none', nullable=False))
    op.create_index('ix_recordings_unarchived', 'recordings', ['id'], unique=False,
                    postgresql_where=sa.text("archive_status = 'none' AND deleted_at IS NULL"))
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'archive.%'")
    op.drop_index('ix_recordings_unarchived', table_name='recordings')
    op.drop_column('recordings', 'archive_status')
