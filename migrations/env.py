import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

import nodus.models  # noqa: F401  (регистрирует таблицы в metadata)
from nodus.db import Base, database_url, schema_filter

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _url() -> str:
    # адрес можно передать программно (тесты), иначе берётся из окружения
    # миграции идут под владельцем базы (NODUS_MIGRATE_URL), приложение — под app_rw
    return (
        config.attributes.get("url")
        or os.environ.get("NODUS_MIGRATE_URL")
        or database_url()
    )


def run_migrations_offline() -> None:
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=schema_filter,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_url())
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=schema_filter,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
