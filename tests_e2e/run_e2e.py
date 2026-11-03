"""Поднимает отдельную базу и сервер, гоняет браузерный сценарий, убирает за собой.

Нужны: PostgreSQL (NODUS_TEST_ADMIN_URL), playwright с Chromium, собранный web/dist.
"""

import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
ADMIN_URL = os.environ.get(
    "NODUS_TEST_ADMIN_URL",
    "postgresql+psycopg://nodus_test:nodus_test@localhost/postgres",
)
DB = "nodus_e2e"
PORT = os.environ.get("NODUS_E2E_PORT", "8765")


def conninfo(db: str | None = None) -> str:
    u = make_url(ADMIN_URL).set(drivername="postgresql")
    if db:
        u = u.set(database=db)
    return u.render_as_string(hide_password=False)


def drop_db() -> None:
    with psycopg.connect(conninfo(), autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')


def main() -> int:
    if not (ROOT / "web" / "dist" / "index.html").is_file():
        sys.exit("Нет web/dist: сначала make web-build")
    drop_db()
    with psycopg.connect(conninfo(), autocommit=True) as c:
        c.execute(f'CREATE DATABASE "{DB}"')
    url = make_url(ADMIN_URL).set(database=DB).render_as_string(hide_password=False)
    env = {
        **os.environ,
        "NODUS_DATABASE_URL": url,
        "NODUS_SECRET_KEY": Fernet.generate_key().decode(),
        "NODUS_NEW_PASSWORD": "Initial-Secret-Pass-1",
    }
    py = sys.executable
    subprocess.run(
        [py, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True
    )
    if os.environ.get("NODUS_E2E_CASE") == "phones":
        with psycopg.connect(conninfo(DB), autocommit=True) as c:
            c.execute(
                "UPDATE settings SET value = 'false' WHERE key = 'auth.cookie_secure'"
            )
    # администратора создаст мастер первоначальной настройки: ему нужен ключ установки
    code = subprocess.run([py, "-m", "nodus.cli", "setup-code"], cwd=ROOT, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()  # fmt: skip
    env["NODUS_E2E_SETUP_CODE"] = code
    server = subprocess.Popen(
        [py, "-m", "uvicorn", "nodus.main:app", "--port", PORT],
        cwd=ROOT / "server", env=env, start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        for _ in range(40):
            try:
                urllib.request.urlopen(f"http://localhost:{PORT}/api/health", timeout=1)  # noqa: S310
                break
            except OSError:
                time.sleep(0.5)
        else:
            sys.exit("Сервер не поднялся")
        res = subprocess.run(
            [
                py,
                str(
                    ROOT
                    / "tests_e2e"
                    / (
                        "phone_workspace.py"
                        if os.environ.get("NODUS_E2E_CASE") == "phones"
                        else "e2e.py"
                    )
                ),
            ],
            env={**env, "NODUS_E2E_BASE": f"http://localhost:{PORT}"},
        )
        return res.returncode
    finally:
        os.killpg(server.pid, signal.SIGTERM)
        server.wait(timeout=10)
        drop_db()


if __name__ == "__main__":
    sys.exit(main())
