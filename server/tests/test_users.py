import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from .helpers import PASSWORD, login, login_admin, make_user

NEW_PW = "Another-Strong-Pass-55"


@pytest.fixture()
def admin(client, fake_clock):
    aid, secret = make_user(client.engine, "admin", "administrator", totp=True,
                            must_change_password=False)  # fmt: skip
    login_admin(client, fake_clock, "admin", secret)
    client.admin_id, client.admin_secret = aid, secret
    return client


def role_id(client, name):
    return next(r["id"] for r in client.get("/api/roles").json() if r["name"] == name)


def test_operator_has_no_access_to_user_management(client):
    make_user(client.engine, "petrov", "operator")
    login(client, "petrov")
    assert client.get("/api/users").status_code == 403
    assert client.get("/api/roles").status_code == 403


def test_unauthenticated_has_no_access(client):
    assert client.get("/api/users").status_code == 401


def test_admin_creates_user_who_must_change_password(admin):
    rid = role_id(admin, "operator")
    r = admin.post("/api/users", json={"login": "ivanov", "full_name": "Иванов И.",
                                       "role_id": rid, "password": NEW_PW})  # fmt: skip
    assert r.status_code == 201
    assert r.json()["role"] == "operator" and r.json()["must_change_password"] is True
    assert NEW_PW not in r.text and "password_hash" not in r.text and "argon2" not in r.text
    dup = admin.post("/api/users", json={"login": "IVANOV", "role_id": rid, "password": NEW_PW})
    assert dup.status_code == 409
    weak = admin.post("/api/users", json={"login": "sidorov", "role_id": rid, "password": "123"})
    assert weak.status_code == 422
    badlogin = admin.post("/api/users", json={"login": "a b", "role_id": rid, "password": NEW_PW})
    assert badlogin.status_code == 422

    other = TestClient(admin.app)
    assert (
        other.post("/api/auth/login", json={"login": "ivanov", "password": NEW_PW}).status_code
        == 200
    )
    assert other.get("/api/auth/me").json()["password_change_required"] is True


def test_role_permissions_grant_access(admin):
    make_user(admin.engine, "petrov", "operator", must_change_password=False)
    op = TestClient(admin.app)
    op.post("/api/auth/login", json={"login": "petrov", "password": PASSWORD})
    assert op.get("/api/users").status_code == 403

    rid = role_id(admin, "operator")
    r = admin.put(f"/api/roles/{rid}/permissions", json={"codes": ["users.manage", "paging.send"]})
    assert r.status_code == 200
    assert op.get("/api/users").status_code == 200  # права читаются на каждый запрос
    assert "paging.send" in op.get("/api/auth/me").json()["permissions"]

    admin.put(f"/api/roles/{rid}/permissions", json={"codes": []})
    assert op.get("/api/users").status_code == 403

    assert admin.put(f"/api/roles/{rid}/permissions", json={"codes": ["nope"]}).status_code == 422
    admin_rid = role_id(admin, "administrator")
    assert admin.put(f"/api/roles/{admin_rid}/permissions", json={"codes": []}).status_code == 409


def test_last_administrator_is_protected(admin):
    uid = admin.admin_id
    assert admin.patch(f"/api/users/{uid}", json={"is_active": False}).status_code == 409
    op = role_id(admin, "operator")
    assert admin.patch(f"/api/users/{uid}", json={"role_id": op}).status_code == 409


def test_deactivate_kills_sessions(admin):
    make_user(admin.engine, "petrov", "operator")
    uid = admin.get("/api/users").json()
    petrov = next(u["id"] for u in uid if u["login"] == "petrov")
    op = TestClient(admin.app)
    op.post("/api/auth/login", json={"login": "petrov", "password": PASSWORD})
    assert op.get("/api/auth/me").status_code == 200
    r = admin.patch(f"/api/users/{petrov}", json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert op.get("/api/auth/me").status_code == 401
    assert (
        op.post("/api/auth/login", json={"login": "petrov", "password": PASSWORD}).status_code
        == 401
    )


def test_reset_password_unlock_and_reset_totp(admin, fake_clock):
    petrov, _ = make_user(admin.engine, "petrov", "operator")
    for _ in range(5):
        TestClient(admin.app).post(
            "/api/auth/login", json={"login": "petrov", "password": "bad-bad-bad-1"}
        )
    assert next(u for u in admin.get("/api/users").json() if u["id"] == petrov)["locked"] is True
    assert admin.post(f"/api/users/{petrov}/unlock").json()["locked"] is False

    r = admin.post(f"/api/users/{petrov}/reset-password", json={"password": NEW_PW})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    op = TestClient(admin.app)
    assert (
        op.post("/api/auth/login", json={"login": "petrov", "password": NEW_PW}).status_code == 200
    )

    # сброс второго фактора у администратора: при следующем входе настраивается заново
    other_admin, _ = make_user(admin.engine, "admin2", "administrator", totp=True)
    assert admin.post(f"/api/users/{other_admin}/reset-totp").json()["has_totp"] is False
    a2 = TestClient(admin.app)
    fake_clock.advance(31)
    st = a2.post("/api/auth/login", json={"login": "admin2", "password": PASSWORD}).json()["status"]
    assert st == "mfa_enroll_required"


def test_changes_are_audited(admin):
    make_user(admin.engine, "petrov", "operator")
    pid = next(u["id"] for u in admin.get("/api/users").json() if u["login"] == "petrov")
    admin.patch(f"/api/users/{pid}", json={"full_name": "Петров"})
    with admin.engine.connect() as c:
        actions = [r[0] for r in c.execute(sa.text("SELECT action FROM audit_log"))]
    assert "user_changed" in actions and "login_ok" in actions


def test_last_login_and_timezone_exposed(admin):
    users = admin.get("/api/users").json()
    me = next(u for u in users if u["login"] == "admin")
    assert me["last_login"] is not None
    assert admin.get("/api/auth/me").json()["timezone"] == "Asia/Yekaterinburg"
