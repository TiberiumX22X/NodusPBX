import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import password_recovery as recovery
from nodus import throttle
from nodus.models import AuditLog, PasswordRecovery, User, UserTotp
from nodus.security import hash_password, token_hash
from tests.helpers import PASSWORD, login, login_admin, make_user

NEW_PASSWORD = "Fresh-Long-Password-992"


def issue(client, uid):
    with Session(client.engine) as db:
        data = recovery.issue(db, uid)
        db.commit()
        return data["code"]


def submit(client, code, who="petrov", password=NEW_PASSWORD):
    return client.post("/api/auth/recover-password", json={
        "login": who, "code": code, "new_password": password,
    })


def test_recovery_revokes_sessions_but_preserves_totp(client, fake_clock):
    uid, secret = make_user(client.engine, "petrov", "administrator", totp=True)
    login_admin(client, fake_clock, "petrov", secret)
    session_cookie = client.cookies.get("nodus_session")
    assert session_cookie
    code = issue(client, uid)
    with Session(client.engine) as db:
        row = db.get(PasswordRecovery, uid)
        assert row.token_hash == token_hash(code) and row.token_hash != code
    result = submit(client, code)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    assert "nodus_session=" in result.headers["set-cookie"]
    assert client.get("/api/auth/me", headers={"cookie": f"nodus_session={session_cookie}"}).status_code == 401
    assert submit(client, code).status_code == 400
    assert login(client, "petrov", PASSWORD).status_code == 401
    assert login(client, "petrov", NEW_PASSWORD).json()["status"] == "mfa_required"
    with Session(client.engine) as db:
        assert db.scalar(select(UserTotp).where(UserTotp.user_id == uid)).confirmed_at is not None
        assert code not in json.dumps([r.details for r in db.scalars(select(AuditLog))])


@pytest.mark.parametrize("case", ["unknown", "wrong", "expired", "inactive", "deleted", "changed"])
def test_bad_codes_are_uniform_and_do_not_change_password(client, fake_clock, case):
    uid, _ = make_user(client.engine, "petrov")
    code = issue(client, uid)
    who = "nobody" if case == "unknown" else "petrov"
    if case == "wrong":
        code = "invalid"
    if case == "expired":
        fake_clock.advance(901)
    with Session(client.engine) as db:
        user = db.get(User, uid)
        if case == "inactive":
            user.is_active = False
        if case == "deleted":
            user.is_deleted = True
        if case == "changed":
            user.password_hash = hash_password("Another-Safe-Password-98")
        db.commit()
        before = user.password_hash
    response = submit(client, code, who)
    assert response.status_code == 400 and response.json()["detail"] == recovery.BAD_CODE
    with Session(client.engine) as db:
        assert db.get(User, uid).password_hash == before


def test_rotation_and_policy_failure(client):
    uid, _ = make_user(client.engine, "petrov")
    old, new = issue(client, uid), issue(client, uid)
    assert submit(client, old).status_code == 400
    assert submit(client, new, password="short").status_code == 422
    assert submit(client, new, password=PASSWORD).status_code == 422
    assert submit(client, new).status_code == 200


def test_code_issuance_requires_user_management(client, fake_clock):
    uid, _ = make_user(client.engine, "petrov")
    path = f"/api/users/{uid}/recovery-code"
    assert client.post(path).status_code == 401
    login(client, "petrov")
    assert client.post(path).status_code == 403
    _, secret = make_user(client.engine, "boss", "administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    response = client.post(path)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json()["login"] == "petrov"
    with Session(client.engine) as db:
        user = db.get(User, uid)
        user.is_active = False
        db.commit()
    assert client.post(path).status_code == 422


def test_recovery_attempts_are_throttled_without_locking_account(client, monkeypatch):
    uid, _ = make_user(client.engine, "petrov")
    monkeypatch.setattr(throttle, "MAX_FAILURES", 3)
    for _ in range(3):
        assert submit(client, "bad").status_code == 400
    assert submit(client, "bad").status_code == 429
    with Session(client.engine) as db:
        assert db.get(User, uid).locked_until is None


def test_same_code_cannot_be_consumed_concurrently(client):
    uid, _ = make_user(client.engine, "petrov")
    code = issue(client, uid)

    def consume(_):
        with Session(client.engine) as db:
            try:
                recovery.recover(db, "petrov", code, NEW_PASSWORD, None)
                db.commit()
                return "ok"
            except recovery.RecoveryError:
                db.rollback()
                return "rejected"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(consume, range(2))) == ["ok", "rejected"]


def test_cli_issues_code_without_changing_password(client, monkeypatch, capsys):
    from nodus import cli

    uid, _ = make_user(client.engine, "petrov")
    monkeypatch.setattr(cli, "make_engine", lambda: client.engine)
    assert cli.main(["password-recovery", "petrov"]) == 0
    output = capsys.readouterr().out
    code = next(line.split(": ", 1)[1] for line in output.splitlines() if line.startswith("Код:"))
    with Session(client.engine) as db:
        assert db.get(PasswordRecovery, uid).token_hash == token_hash(code)
    assert login(client, "petrov").status_code == 200
    assert submit(client, code).status_code == 200


def test_recovery_rechecks_account_after_concurrent_change(client):
    uid, _ = make_user(client.engine, "petrov")
    code = issue(client, uid)
    with Session(client.engine) as stale:
        user = stale.get(User, uid)
        assert user.is_active
        with Session(client.engine) as other:
            other.get(User, uid).is_active = False
            other.commit()
        with pytest.raises(recovery.RecoveryError, match=recovery.BAD_CODE):
            recovery.recover(stale, "petrov", code, NEW_PASSWORD, None)
