import pytest

from nodus import cli

from .helpers import PASSWORD, login, make_user


def test_create_admin_via_cli(client, monkeypatch):
    monkeypatch.setenv(
        "NODUS_DATABASE_URL", client.engine.url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("NODUS_NEW_PASSWORD", "Initial-Secret-Pass-1")
    assert cli.main(["create-admin", "root"]) == 0
    r = login(client, "root", "Initial-Secret-Pass-1")
    assert r.json()["status"] == "mfa_enroll_required"
    assert r.json()["password_change_required"] is True


def test_cli_rejects_weak_password(client, monkeypatch):
    monkeypatch.setenv(
        "NODUS_DATABASE_URL", client.engine.url.render_as_string(hide_password=False)
    )
    monkeypatch.setenv("NODUS_NEW_PASSWORD", "short")
    with pytest.raises(SystemExit):
        cli.main(["create-admin", "root"])


def test_cli_unlock(client, monkeypatch):
    monkeypatch.setenv(
        "NODUS_DATABASE_URL", client.engine.url.render_as_string(hide_password=False)
    )
    make_user(client.engine, "petrov")
    for _ in range(5):
        login(client, "petrov", "bad-bad-bad-1")
    assert login(client, "petrov").status_code == 401
    assert cli.main(["unlock", "petrov"]) == 0
    assert login(client, "petrov", PASSWORD).status_code == 200


def test_allow_http_switches_cookie_secure(client, monkeypatch):
    import sqlalchemy as sa

    with client.engine.begin() as c:
        c.execute(sa.text("UPDATE settings SET value = 'true' WHERE key = 'auth.cookie_secure'"))
    monkeypatch.setenv(
        "NODUS_DATABASE_URL", client.engine.url.render_as_string(hide_password=False)
    )
    assert cli.main(["allow-http"]) == 0
    with client.engine.connect() as c:
        assert (
            c.scalar(sa.text("select value from settings where key='auth.cookie_secure'")) is False
        )
        assert (
            c.scalar(sa.text("select count(*) from audit_log where action='cli_allow_http'")) == 1
        )
