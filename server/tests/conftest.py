"""Общие фикстуры. Для тестов БД нужен PostgreSQL (см. NODUS_TEST_ADMIN_URL)."""

import os
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
ADMIN_URL = os.environ.get(
    "NODUS_TEST_ADMIN_URL", "postgresql+psycopg://nodus_test:nodus_test@localhost/postgres"
)


def alembic_config(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["url"] = url
    return cfg


@pytest.fixture()
def fresh_db_url():
    """Пустая база на каждый тест; удаляется после теста."""
    name = "nodus_t_" + uuid.uuid4().hex[:10]
    admin = sa.create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            c.execute(sa.text(f'CREATE DATABASE "{name}"'))
    except sa.exc.OperationalError as e:  # pragma: no cover
        pytest.fail(f"PostgreSQL недоступен для тестов ({ADMIN_URL}): {e}")
    url = make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
    try:
        yield url
    finally:
        with admin.connect() as c:
            c.execute(sa.text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture()
def migrated_engine(fresh_db_url):
    from alembic import command

    command.upgrade(alembic_config(fresh_db_url), "head")
    engine = sa.create_engine(fresh_db_url)
    yield engine
    engine.dispose()


# ---- фикстуры для проверки API -------------------------------------------------------------


class FakeClock:
    """Управляемые часы: тесты двигают время вперёд."""

    def __init__(self):
        from datetime import UTC, datetime

        self.now = datetime.now(UTC).replace(microsecond=0)

    def advance(self, seconds: float):
        from datetime import timedelta

        self.now += timedelta(seconds=seconds)

    def __call__(self):
        return self.now


@pytest.fixture()
def fake_clock(monkeypatch):
    import nodus.clock

    c = FakeClock()
    monkeypatch.setattr(nodus.clock, "utcnow", c)
    return c


@pytest.fixture()
def client(migrated_engine, monkeypatch, fake_clock):
    from cryptography.fernet import Fernet
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import Session

    from nodus import deps
    from nodus.deps import get_db
    from nodus.main import app
    from nodus.provision_app import app as provision_app

    monkeypatch.setattr(
        deps, "_engine", migrated_engine
    )  # для кода, что берёт движок сам (WebSocket)
    monkeypatch.setenv("NODUS_SECRET_KEY", Fernet.generate_key().decode())

    def override():
        with Session(migrated_engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = override
    provision_app.dependency_overrides[get_db] = override
    with migrated_engine.begin() as c:  # тесты идут по http, а не https
        c.execute(sa.text("UPDATE settings SET value = 'false' WHERE key = 'auth.cookie_secure'"))
    with TestClient(app) as tc:
        tc.engine = migrated_engine
        yield tc
    app.dependency_overrides.clear()
    provision_app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from nodus import throttle

    throttle.reset()
    yield
    throttle.reset()


@pytest.fixture(autouse=True)
def _hints_file(tmp_path, monkeypatch):
    """Файл подсказок BLF в тестах — во временной папке, а не в /etc/asterisk."""
    monkeypatch.setenv("NODUS_HINTS_FILE", str(tmp_path / "nodus_hints.conf"))
