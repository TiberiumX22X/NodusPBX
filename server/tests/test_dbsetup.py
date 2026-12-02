import uuid

import psycopg
import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.engine import make_url

from nodus import dbsetup

from .conftest import ADMIN_URL, alembic_config


@pytest.fixture()
def provisioned():
    name = "nodus_p_" + uuid.uuid4().hex[:8]
    pw = dbsetup.provision(ADMIN_URL, name)

    def url(role):  # хост и порт берём из адреса стенда целиком (кластер может быть не на 5432)
        return (
            make_url(ADMIN_URL)
            .set(username=role, password=pw[role], database=name)
            .render_as_string(hide_password=False)
        )

    command.upgrade(alembic_config(url(dbsetup.OWNER)), "head")
    dbsetup.apply_grants(url(dbsetup.OWNER))
    yield pw, url, name
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def test_roles_created_with_expected_attributes(provisioned):
    _, url, _ = provisioned
    eng = sa.create_engine(ADMIN_URL)
    with eng.connect() as c:
        rows = {
            r[0]: r
            for r in c.execute(
                sa.text(
                    "select rolname, rolsuper, rolreplication, rolcanlogin from pg_roles "
                    "where rolname = any(:n)"
                ),
                {"n": list(dbsetup.ROLES)},
            )
        }
    eng.dispose()
    assert set(rows) == set(dbsetup.ROLES)
    assert rows["replicator"][2] is True
    assert not any(r[1] for r in rows.values())  # никто не суперпользователь
    assert all(r[3] for r in rows.values())


def test_app_role_can_work_but_not_rewrite_audit(provisioned):
    _, url, _ = provisioned
    eng = sa.create_engine(url(dbsetup.APP))
    with eng.begin() as c:
        c.execute(
            sa.text(
                "update settings set value = '7'::jsonb where key = 'recordings.retention_days'"
            )
        )
        c.execute(sa.text("insert into audit_log (action) values ('t')"))
        assert c.scalar(sa.text("select count(*) from users")) == 0
    for stmt in (
        "update audit_log set action = 'x'",
        "delete from audit_log",
        "drop table settings",
        "select * from alembic_version",
    ):
        with pytest.raises(sa.exc.DBAPIError), eng.begin() as c:
            c.execute(sa.text(stmt))
    eng.dispose()


def test_report_role_is_read_only_without_secrets(provisioned):
    _, url, _ = provisioned
    eng = sa.create_engine(url(dbsetup.REPORT))
    with eng.begin() as c:
        assert c.scalar(sa.text("select count(*) from extensions")) == 0
        c.execute(sa.text("select id, login, role_id from users"))
    for stmt in (
        "insert into audit_log (action) values ('x')",
        "select * from extension_secrets",
        "select secret_encrypted from user_totp",
        "select password_hash from users",
        "select * from sessions",
        "select * from password_recovery",
    ):
        with pytest.raises(sa.exc.DBAPIError), eng.begin() as c:
            c.execute(sa.text(stmt))
    eng.dispose()


def test_provision_twice_rotates_passwords_and_keeps_database(provisioned):
    pw, url, name = provisioned
    again = dbsetup.provision(ADMIN_URL, name)
    assert again[dbsetup.APP] != pw[dbsetup.APP]
    host = make_url(ADMIN_URL).host or "localhost"
    with psycopg.connect(f"postgresql://app_rw:{again['app_rw']}@{host}/{name}") as c:
        assert c.execute("select count(*) from settings").fetchone()[0] > 0


def test_env_lines_contain_urls_only_for_existing_roles():
    pw = {r: "p" + r for r in dbsetup.ROLES}
    lines = dbsetup.env_lines(pw, "nodus", "127.0.0.1", 5432)
    assert lines[0].startswith("NODUS_DATABASE_URL=postgresql+psycopg://app_rw:")
    assert lines[1].startswith("NODUS_MIGRATE_URL=postgresql+psycopg://nodus_owner:")


def test_asterisk_role_can_append_queue_log_but_not_read_or_change_it(provisioned):
    _, url, _ = provisioned
    eng = sa.create_engine(url(dbsetup.ASTERISK))
    with eng.begin() as c:
        c.execute(sa.text("insert into queue_log (queuename, event) values ('q', 'ENTERQUEUE')"))
    for stmt in (
        "select * from queue_log",
        "delete from queue_log",
        "update queue_log set agent='x'",
    ):
        with pytest.raises(sa.exc.DBAPIError), eng.begin() as c:
            c.execute(sa.text(stmt))
    eng.dispose()
