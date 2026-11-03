import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy.exc import DBAPIError, IntegrityError

import nodus.models  # noqa: F401
from nodus.db import Base, schema_filter

from .conftest import alembic_config

CORE_TABLES = {
    "number_ranges", "extensions", "groups", "extension_groups", "extension_secrets",
    "users", "roles", "permissions", "role_permissions", "user_totp", "sessions", "audit_log",
    "nodes", "settings", "update_history", "install_info", "node_alerts",
}  # fmt: skip


def test_upgrade_downgrade_upgrade(fresh_db_url):
    cfg = alembic_config(fresh_db_url)
    command.upgrade(cfg, "head")
    engine = sa.create_engine(fresh_db_url)
    assert CORE_TABLES <= set(sa.inspect(engine).get_table_names())
    command.downgrade(cfg, "base")
    left = set(sa.inspect(engine).get_table_names()) - {"alembic_version"}
    assert left == set()
    command.upgrade(cfg, "head")
    engine.dispose()


def test_models_match_migrations(migrated_engine):
    with migrated_engine.connect() as conn:
        diff = compare_metadata(
            MigrationContext.configure(conn, opts={"include_object": schema_filter}), Base.metadata
        )
    assert diff == []


def test_pjsip_model_columns_exist_in_asterisk_tables(migrated_engine):
    insp = sa.inspect(migrated_engine)
    for table in Base.metadata.sorted_tables:
        if table.name.startswith("ps_"):
            have = {c["name"] for c in insp.get_columns(table.name)}
            assert {c.name for c in table.columns} <= have, table.name


def test_seed_settings_and_roles(migrated_engine):
    with migrated_engine.connect() as c:
        settings = dict(c.execute(sa.text("SELECT key, value FROM settings")).all())
        assert settings["calls.max_concurrent"] == 150
        assert settings["paging.sip_pool"] == 100
        assert settings["calls.pool_regular"] == 50
        assert settings["recordings.retention_days"] == 60
        assert settings["antifraud.mode"] == "observe"
        roles = {r[0] for r in c.execute(sa.text("SELECT name FROM roles"))}
        assert roles == {
            "administrator",
            "operator",
            "dispatcher",
            "auditor",
            "conference_operator",
        }
        total = c.execute(sa.text("SELECT count(*) FROM permissions")).scalar()
        admin = c.execute(
            sa.text(
                "SELECT count(*) FROM role_permissions rp JOIN roles r ON r.id = rp.role_id "
                "WHERE r.name = 'administrator'"
            )
        ).scalar()
        assert admin == total > 0
        others = c.execute(
            sa.text(
                "SELECT count(*) FROM role_permissions rp JOIN roles r ON r.id = rp.role_id "
                "WHERE r.name NOT IN ('administrator', 'conference_operator', 'dispatcher')"
            )
        ).scalar()
        assert (
            others == 0
        )  # права остальным назначает администратор; оператор конференций и диспетчер — по одному праву


def test_extension_number_unique_among_alive(migrated_engine):
    ins = sa.text("INSERT INTO extensions (number, name) VALUES (:n, 'x')")
    with migrated_engine.begin() as c:
        c.execute(ins, {"n": "1001"})
    with pytest.raises(IntegrityError), migrated_engine.begin() as c:
        c.execute(ins, {"n": "1001"})
    with migrated_engine.begin() as c:
        c.execute(sa.text("UPDATE extensions SET is_deleted = true, deleted_at = now()"))
        c.execute(ins, {"n": "1001"})  # удалённый номер можно выдать заново
        row = c.execute(
            sa.text("SELECT max_registrations, srtp_mode FROM extensions WHERE NOT is_deleted")
        ).one()
        assert tuple(row) == (5, "off")


def test_number_range_check(migrated_engine):
    ok = sa.text("INSERT INTO number_ranges (range_start, range_end) VALUES (:a, :b)")
    with migrated_engine.begin() as c:
        c.execute(ok, {"a": "1000", "b": "1999"})
    for a, b in (("2000", "1000"), ("100", "1999")):
        with pytest.raises(IntegrityError), migrated_engine.begin() as c:
            c.execute(ok, {"a": a, "b": b})


def test_audit_log_append_only(migrated_engine):
    with migrated_engine.begin() as c:
        c.execute(sa.text("INSERT INTO audit_log (action) VALUES ('login')"))
    for stmt in ("UPDATE audit_log SET action = 'x'", "DELETE FROM audit_log",
                 "TRUNCATE audit_log"):  # fmt: skip
        with pytest.raises(DBAPIError, match="запрещены"), migrated_engine.begin() as c:
            c.execute(sa.text(stmt))


def test_install_info_single_row(migrated_engine):
    with migrated_engine.connect() as c:
        assert c.execute(sa.text("SELECT count(*) FROM install_info")).scalar() == 1
        assert c.execute(sa.text("SELECT installation_id FROM install_info")).scalar()
    with pytest.raises(IntegrityError), migrated_engine.begin() as c:
        c.execute(sa.text("INSERT INTO install_info (id) VALUES (2)"))


def test_login_unique_case_insensitive(migrated_engine):
    with migrated_engine.begin() as c:
        rid = c.execute(sa.text("SELECT id FROM roles WHERE name = 'operator'")).scalar()
        ins = sa.text("INSERT INTO users (login, password_hash, role_id) VALUES (:l, 'h', :r)")
        c.execute(ins, {"l": "Ivanov", "r": rid})
    with pytest.raises(IntegrityError), migrated_engine.begin() as c:
        c.execute(ins, {"l": "ivanov", "r": rid})
