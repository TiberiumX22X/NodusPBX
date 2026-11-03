import pytest

from .helpers import PASSWORD, login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "admin", "administrator", totp=True,
                          must_change_password=False)  # fmt: skip
    login_admin(client, fake_clock, "admin", secret)
    return client


def test_settings_list_and_change(admin):
    items = {s["key"]: s["value"] for s in admin.get("/api/settings").json()}
    assert items["auth.password_min_length"] == 12
    r = admin.put("/api/settings/auth.password_min_length", json={"value": 14})
    assert r.status_code == 200
    items = {s["key"]: s["value"] for s in admin.get("/api/settings").json()}
    assert items["auth.password_min_length"] == 14
    log = admin.get("/api/audit", params={"action": "setting_changed"}).json()
    assert log["total"] == 1 and log["items"][0]["details"] == {"old": 12, "new": 14}


def test_new_policy_is_applied(admin):
    admin.put("/api/settings/auth.password_min_length", json={"value": 20})
    rid = next(r["id"] for r in admin.get("/api/roles").json() if r["name"] == "operator")
    r = admin.post(
        "/api/users", json={"login": "ivanov", "role_id": rid, "password": "Quite-Long-Pass-1"}
    )
    assert r.status_code == 422 and "20" in r.json()["detail"]


@pytest.mark.parametrize(
    ("key", "value", "code"),
    [
        ("auth.password_min_length", 3, 422),  # ниже допустимого
        ("auth.password_min_length", "12", 422),  # не тот тип
        ("auth.cookie_secure", 1, 422),  # bool не заменяется числом
        ("auth.totp_required_roles", [1], 422),
        ("auth.no_such_key", 1, 404),
    ],
)
def test_settings_validation(admin, key, value, code):
    assert admin.put(f"/api/settings/{key}", json={"value": value}).status_code == code


def test_settings_and_audit_need_permissions(client):
    make_user(client.engine, "petrov", "operator")
    login(client, "petrov", PASSWORD)
    assert client.get("/api/settings").status_code == 403
    assert client.put("/api/settings/auth.lockout_minutes", json={"value": 5}).status_code == 403
    assert client.get("/api/audit").status_code == 403


def test_audit_unavailable_after_logout(admin):
    make_user(admin.engine, "petrov", "operator")
    login_name = "nobody"
    admin.post("/api/auth/logout")
    for _ in range(3):
        login(admin, login_name)
    # вернуть вход админа нельзя без кода; смотрим журнал через БД-независимо: права нужны
    assert admin.get("/api/audit").status_code == 401


def test_audit_listing(admin):
    page = admin.get("/api/audit", params={"limit": 2}).json()
    assert page["total"] >= 2 and len(page["items"]) == 2
    assert page["items"][0]["id"] > page["items"][1]["id"]  # новые сверху
    only = admin.get("/api/audit", params={"login": "ADMIN", "action": "login_ok"}).json()
    assert only["total"] == 1 and only["items"][0]["login"] == "admin"
    assert admin.get("/api/audit", params={"limit": 0}).status_code == 422
