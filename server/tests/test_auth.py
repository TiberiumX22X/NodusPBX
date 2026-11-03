import sqlalchemy as sa

from .helpers import PASSWORD, code_at, login, login_admin, make_user


def audit_actions(engine):
    with engine.connect() as c:
        return [r[0] for r in c.execute(sa.text("SELECT action FROM audit_log ORDER BY id"))]


def test_operator_login_and_me(client):
    make_user(client.engine, "petrov", "operator")
    r = login(client, "petrov")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    me = client.get("/api/auth/me").json()
    assert me["user"]["role"] == "operator" and me["permissions"] == []


def test_unknown_login_and_bad_password_look_the_same(client):
    make_user(client.engine, "petrov")
    a = login(client, "petrov", "wrong-password-1")
    b = login(client, "nobody", "wrong-password-1")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()
    assert "login_failed" in audit_actions(client.engine)


def test_login_case_insensitive(client):
    make_user(client.engine, "Petrov")
    assert login(client, "pETROV").status_code == 200


def test_lockout_and_unlock_by_time(client, fake_clock):
    make_user(client.engine, "petrov")
    for _ in range(5):
        assert login(client, "petrov", "bad-password-x").status_code == 401
    # заблокирован: даже верный пароль не пускает, и ответ тот же
    r = login(client, "petrov")
    assert r.status_code == 401 and r.json()["detail"] == "Неверный логин или пароль"
    assert "account_locked" in audit_actions(client.engine)
    fake_clock.advance(15 * 60 + 1)
    assert login(client, "petrov").status_code == 200


def test_admin_requires_enrollment_then_second_factor(client, fake_clock):
    make_user(client.engine, "admin", "administrator", must_change_password=False)
    r = login(client, "admin")
    assert r.json()["status"] == "mfa_enroll_required"
    assert client.get("/api/auth/me").json() == {"status": "mfa_enroll_required", "can_skip": True}
    assert client.get("/api/users").status_code == 401  # до второго фактора доступа нет

    enroll = client.post("/api/auth/totp/enroll").json()
    secret = enroll["secret"]
    assert enroll["uri"].startswith("otpauth://totp/") and "NodusPBX" in enroll["uri"]
    bad = client.post("/api/auth/totp/confirm", json={"code": "000000"})
    assert bad.status_code == 401
    ok = client.post("/api/auth/totp/confirm", json={"code": code_at(secret, fake_clock)})
    assert ok.status_code == 200
    assert client.get("/api/users").status_code == 200
    assert client.post("/api/auth/totp/enroll").status_code == 409  # уже настроен

    # следующий вход требует код
    client.post("/api/auth/logout")
    fake_clock.advance(31)
    assert login(client, "admin").json()["status"] == "mfa_required"
    assert client.get("/api/users").status_code == 401
    assert client.post("/api/auth/totp/verify", json={"code": "123456"}).status_code == 401
    good = client.post("/api/auth/totp/verify", json={"code": code_at(secret, fake_clock)})
    assert good.status_code == 200
    assert client.get("/api/users").status_code == 200


def test_totp_code_cannot_be_replayed(client, fake_clock):
    _, secret = make_user(client.engine, "admin", "administrator", totp=True,
                          must_change_password=False)  # fmt: skip
    login_admin(client, fake_clock, "admin", secret)
    used = code_at(secret, fake_clock)
    client.post("/api/auth/logout")
    # тот же шаг времени, тот же код: отвергается
    assert login(client, "admin").json()["status"] == "mfa_required"
    assert client.post("/api/auth/totp/verify", json={"code": used}).status_code == 401
    fake_clock.advance(31)
    assert client.post("/api/auth/totp/verify",
                       json={"code": code_at(secret, fake_clock)}).status_code == 200  # fmt: skip


def test_wrong_codes_lock_account(client, fake_clock):
    _, secret = make_user(client.engine, "admin", "administrator", totp=True,
                          must_change_password=False)  # fmt: skip
    login(client, "admin")
    for _ in range(5):
        assert client.post("/api/auth/totp/verify", json={"code": "111111"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401  # сессии сброшены
    assert login(client, "admin").status_code == 401  # заблокирован


def test_logout_and_session_expiry(client, fake_clock):
    make_user(client.engine, "petrov")
    login(client, "petrov")
    assert client.get("/api/auth/me").status_code == 200
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    login(client, "petrov")
    fake_clock.advance(480 * 60 + 1)
    assert client.get("/api/auth/me").status_code == 401


def test_inactive_user_cannot_login(client):
    make_user(client.engine, "petrov", is_active=False)
    assert login(client, "petrov").status_code == 401


def test_must_change_password_blocks_until_changed(client):
    make_user(client.engine, "petrov", must_change_password=True)
    assert login(client, "petrov").json()["password_change_required"] is True
    assert client.get("/api/auth/me").json()["password_change_required"] is True
    other = client  # та же сессия
    bad = other.post("/api/auth/change-password",
                     json={"old_password": PASSWORD, "new_password": "short"})  # fmt: skip
    assert bad.status_code == 422 and "короче 12" in bad.json()["detail"]
    same = other.post("/api/auth/change-password",
                      json={"old_password": PASSWORD, "new_password": PASSWORD})  # fmt: skip
    assert same.status_code == 422
    withlogin = other.post("/api/auth/change-password",
                           json={"old_password": PASSWORD, "new_password": "xx-petrov-Strong-99"})  # fmt: skip
    assert withlogin.status_code == 422
    wrong_old = other.post("/api/auth/change-password",
                           json={"old_password": "nope-nope-nope-1", "new_password": "Brand-New-Pass-77"})  # fmt: skip
    assert wrong_old.status_code == 401
    ok = other.post("/api/auth/change-password",
                    json={"old_password": PASSWORD, "new_password": "Brand-New-Pass-77"})  # fmt: skip
    assert ok.status_code == 200
    assert client.get("/api/auth/me").json()["password_change_required"] is False
    client.post("/api/auth/logout")
    assert login(client, "petrov").status_code == 401  # старый пароль не работает
    assert login(client, "petrov", "Brand-New-Pass-77").status_code == 200


def test_password_expires_by_age(client, fake_clock):
    make_user(client.engine, "petrov")
    fake_clock.advance(91 * 86400)
    r = login(client, "petrov")
    assert r.json()["password_change_required"] is True


def test_change_password_revokes_other_sessions(client):
    make_user(client.engine, "petrov")
    from fastapi.testclient import TestClient

    other = TestClient(client.app)
    assert (
        other.post("/api/auth/login", json={"login": "petrov", "password": PASSWORD}).status_code
        == 200
    )
    login(client, "petrov")
    r = client.post("/api/auth/change-password",
                    json={"old_password": PASSWORD, "new_password": "Brand-New-Pass-77"})  # fmt: skip
    assert r.status_code == 200
    assert other.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me").status_code == 200
