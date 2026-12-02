"""Роли и права PostgreSQL при установке.

Запуск: python -m nodus.dbsetup provision|grants. Пароли ролей создаются случайными и
печатаются в stdout строками для файла окружения; в самом коде и в миграциях их нет.
"""

from __future__ import annotations

import argparse
import secrets
import sys

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

OWNER = "nodus_owner"  # владелец БД, под ним идут миграции
APP = "app_rw"  # портал и сервер управления
ASTERISK = "asterisk_rt"  # Asterisk читает настройки (таблицы появятся в среза 1.3)
REPORT = "report_ro"  # отчёты: только чтение, без секретов
REPLICATOR = "replicator"  # потоковая репликация между узлами
PJSIP_TABLES = (
    "ps_endpoints", "ps_aors", "ps_auths", "ps_endpoint_id_ips", "ps_registrations", "ps_contacts",
)  # fmt: skip
ROLES = (OWNER, APP, ASTERISK, REPORT, REPLICATOR)

# таблицы, которые отчётам читать нельзя
HIDDEN_FROM_REPORTS = ("extension_secrets", "user_totp", "sessions", "password_recovery")
USERS_PUBLIC_COLUMNS = ("id", "login", "full_name", "role_id", "is_active", "created_at")


def _connect(url: str, dbname: str | None = None) -> psycopg.Connection:
    u = make_url(url).set(drivername="postgresql")
    if dbname:
        u = u.set(database=dbname)
    return psycopg.connect(u.render_as_string(hide_password=False), autocommit=True)


def provision(admin_url: str, db_name: str) -> dict[str, str]:
    """Создать роли с новыми паролями и базу. Возвращает пароли по именам ролей."""
    passwords = {r: secrets.token_urlsafe(24) for r in ROLES}
    with _connect(admin_url) as conn:
        for role in ROLES:
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            opts = sql.SQL("LOGIN PASSWORD {}").format(sql.Literal(passwords[role]))
            if role == REPLICATOR:
                opts = sql.SQL("LOGIN REPLICATION PASSWORD {}").format(sql.Literal(passwords[role]))
            verb = "ALTER" if exists else "CREATE"
            conn.execute(sql.SQL("{} ROLE {} {}").format(sql.SQL(verb), sql.Identifier(role), opts))
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,)).fetchone():
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(db_name), sql.Identifier(OWNER)
                )
            )
        db = sql.Identifier(db_name)
        conn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(db))
        for role in (APP, ASTERISK, REPORT, REPLICATOR):
            conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, sql.Identifier(role))
            )
    return passwords


def apply_grants(url: str, db_name: str | None = None) -> None:
    """Выдать права на таблицы. Безопасно повторять после каждой миграции."""
    app, rep, ast = sql.Identifier(APP), sql.Identifier(REPORT), sql.Identifier(ASTERISK)
    with _connect(url, db_name) as conn:
        run = conn.execute
        run("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        for role in (app, rep, ast):
            run(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
        run(
            sql.SQL(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}"
            ).format(app)
        )
        run(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(app))
        # журнал действий только на добавление и чтение
        run(sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM {}").format(app))
        run(sql.SQL("REVOKE ALL ON alembic_version FROM {}").format(app))

        run(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(rep))
        for table in HIDDEN_FROM_REPORTS:
            run(sql.SQL("REVOKE ALL ON {} FROM {}").format(sql.Identifier(table), rep))
        run(sql.SQL("REVOKE SELECT ON users FROM {}").format(rep))
        cols = sql.SQL(", ").join(sql.Identifier(c) for c in USERS_PUBLIC_COLUMNS)
        run(sql.SQL("GRANT SELECT ({}) ON users TO {}").format(cols, rep))
        run(sql.SQL("REVOKE ALL ON alembic_version FROM {}").format(rep))
        for table in PJSIP_TABLES:
            run(sql.SQL("REVOKE ALL ON {} FROM {}").format(sql.Identifier(table), rep))

        # Asterisk читает таблицы PJSIP, а регистрации телефонов (ps_contacts) пишет сам
        for table in PJSIP_TABLES:
            ident = sql.Identifier(table)
            run(sql.SQL("GRANT SELECT ON {} TO {}").format(ident, ast))
        run(sql.SQL("GRANT INSERT, UPDATE, DELETE ON ps_contacts TO {}").format(ast))
        # очереди: Asterisk читает настройки и меняет паузы и штрафы участников
        for table in ("queues", "queue_members"):
            run(sql.SQL("GRANT SELECT ON {} TO {}").format(sql.Identifier(table), ast))
        run(sql.SQL("GRANT UPDATE ON queue_members TO {}").format(ast))
        # журнал очередей Asterisk пишет сам (queue_log в realtime): только добавление строк
        run(sql.SQL("GRANT INSERT ON queue_log TO {}").format(ast))
        run(sql.SQL("GRANT USAGE ON SEQUENCE queue_log_id_seq TO {}").format(ast))


def env_lines(passwords: dict[str, str], db_name: str, host: str, port: int) -> list[str]:
    def url(role: str) -> str:
        return f"postgresql+psycopg://{role}:{passwords[role]}@{host}:{port}/{db_name}"

    return [
        f"NODUS_DATABASE_URL={url(APP)}",
        f"NODUS_MIGRATE_URL={url(OWNER)}",
        f"NODUS_REPORT_URL={url(REPORT)}",
        f"NODUS_ASTERISK_DB_PASSWORD={passwords[ASTERISK]}",
        f"NODUS_REPLICATOR_PASSWORD={passwords[REPLICATOR]}",
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="nodus.dbsetup")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("provision", help="создать роли и базу, напечатать строки для nodus.env")
    a.add_argument("--admin-url", required=True)
    a.add_argument("--db", default="nodus")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=5432)
    g = sub.add_parser("grants", help="выдать права на таблицы (после миграций)")
    g.add_argument("--url", required=True, help="адрес владельца базы или суперпользователя")
    args = p.parse_args(argv)
    if args.cmd == "provision":
        pw = provision(args.admin_url, args.db)
        print("\n".join(env_lines(pw, args.db, args.host, args.port)))
    else:
        apply_grants(args.url)
        print("Права выданы", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
