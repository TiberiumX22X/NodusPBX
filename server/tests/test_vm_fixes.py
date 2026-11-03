"""Правки по проверке на рабочей ВМ: второй фактор можно пропустить, роль оператора конференций,
автовыход, список загруженных файлов реестра, колонка «Ответил» в выгрузке."""

import pytest
import sqlalchemy as sa

from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    return client


def set_setting(c, key, value):
    with c.engine.begin() as conn:
        conn.execute(sa.text("UPDATE settings SET value = CAST(:v AS jsonb) WHERE key = :k"),
                     {"v": value, "k": key})  # fmt: skip


def test_skip_second_factor_when_allowed(client):
    make_user(client.engine, "admin", "administrator", must_change_password=False)
    assert login(client, "admin").json()["status"] == "mfa_enroll_required"
    assert client.get("/api/users").status_code == 401
    assert client.post("/api/auth/totp/skip").status_code == 200
    assert client.get("/api/auth/me").json()["status"] == "ok"
    assert client.get("/api/users").status_code == 200


def test_skip_refused_when_forbidden_or_totp_already_set(client):
    set_setting(client, "auth.totp_allow_skip", "false")
    make_user(client.engine, "admin", "administrator", must_change_password=False)
    login(client, "admin")
    assert client.get("/api/auth/me").json()["can_skip"] is False
    assert client.post("/api/auth/totp/skip").status_code == 403
    set_setting(client, "auth.totp_allow_skip", "true")
    make_user(client.engine, "second", "administrator", totp=True, must_change_password=False)
    login(client, "second")
    assert client.post("/api/auth/totp/skip").status_code == 409  # код уже подключён


def test_enable_and_disable_second_factor_from_portal(client, fake_clock):
    from tests.helpers import PASSWORD, code_at

    make_user(client.engine, "admin", "administrator", must_change_password=False)
    login(client, "admin")
    client.post("/api/auth/totp/skip")
    st = client.get("/api/auth/totp/status").json()
    assert st == {"applies": True, "enabled": False, "can_disable": True}
    secret = client.post("/api/auth/totp/enroll").json()["secret"]
    fake_clock.advance(31)
    assert (
        client.post(
            "/api/auth/totp/confirm", json={"code": code_at(secret, fake_clock)}
        ).status_code
        == 200
    )
    assert client.get("/api/auth/totp/status").json()["enabled"] is True
    assert (
        client.post("/api/auth/totp/disable", json={"password": "wrong-password-1"}).status_code
        == 401
    )
    assert client.post("/api/auth/totp/disable", json={"password": PASSWORD}).status_code == 200
    assert client.get("/api/auth/totp/status").json()["enabled"] is False


def test_me_reports_idle_timeout(admin):
    assert admin.get("/api/auth/me").json()["idle_timeout_minutes"] == 30
    assert (
        admin.put("/api/settings/auth.idle_timeout_minutes", json={"value": 15}).status_code == 200
    )
    assert admin.get("/api/auth/me").json()["idle_timeout_minutes"] == 15
    assert (
        admin.put("/api/settings/auth.idle_timeout_minutes", json={"value": 5000}).status_code
        == 422
    )


def test_conference_operator_role_runs_conferences_and_rooms(admin, client, fake_clock):
    r = admin.post("/api/conference-rooms", json={"number": "1700", "name": "Планёрка"})
    assert r.status_code == 201, r.text
    room = r.json()
    make_user(client.engine, "oper", "conference_operator", must_change_password=False)
    admin.post("/api/auth/logout")
    assert login(client, "oper").json()["status"] == "ok"
    perms = client.get("/api/auth/me").json()["permissions"]
    assert perms == ["conferences.operate"]
    assert client.get("/api/conference-rooms").status_code == 200
    assert client.get("/api/conference-groups").status_code == 200
    assert client.get("/api/extensions").status_code == 200  # список для выбора участников
    assert (
        client.post(
            "/api/conference-groups", json={"name": "Утро", "extension_ids": []}
        ).status_code
        == 201
    )
    # оператор — модератор панели: комнаты создаёт, правит и удаляет сам
    made = client.post("/api/conference-rooms", json={"number": "1701", "name": "Х"})
    assert made.status_code == 201, made.text
    assert client.put(f"/api/conference-rooms/{made.json()['id']}",
                      json={"number": "1701", "name": "Новая"}).status_code == 200  # fmt: skip
    assert client.delete(f"/api/conference-rooms/{made.json()['id']}").status_code == 200
    assert client.delete(f"/api/conference-rooms/{room['id']}").status_code == 200
    assert client.post("/api/extensions", json={"number": "1001", "name": "Х"}).status_code == 403


def test_numberplan_files_are_listed(admin):
    csv = "Код;От;До;Ёмкость;Оператор;Регион\n495;0000000;0999999;1000000;Оп;Москва\n".encode()
    r = admin.post("/api/antifraud/numberplan?name=ABC-4xx.csv", content=csv)
    assert r.status_code == 200, r.text
    assert r.json()["file"] == "ABC-4xx.csv"
    files = admin.get("/api/antifraud/numberplan").json()["files"]
    assert [f["name"] for f in files] == ["ABC-4xx.csv"] and files[0]["rows"] == 1
    csv2 = csv.replace(b"495", b"812")
    admin.post("/api/antifraud/numberplan?name=ABC-8xx.csv", content=csv2)
    assert [f["name"] for f in admin.get("/api/antifraud/numberplan").json()["files"]] == [
        "ABC-4xx.csv",
        "ABC-8xx.csv",
    ]
    admin.post("/api/antifraud/numberplan?name=ABC-8xx.csv&replace=true", content=csv2)
    assert [f["name"] for f in admin.get("/api/antifraud/numberplan").json()["files"]] == [
        "ABC-8xx.csv"
    ]
    admin.delete("/api/antifraud/numberplan")
    assert admin.get("/api/antifraud/numberplan").json()["files"] == []


def test_delete_user_is_soft_and_frees_login(admin, client):
    uid = make_user(client.engine, "ivanov", "operator", must_change_password=False)[0]
    assert admin.delete(f"/api/users/{uid}").status_code == 200
    logins = [u["login"] for u in admin.get("/api/users").json()]
    assert "ivanov" not in logins and not any("удалён" in x for x in logins)
    assert admin.delete(f"/api/users/{uid}").status_code == 404
    with client.engine.begin() as conn:
        row = conn.execute(sa.text("SELECT is_deleted, is_active FROM users WHERE id = :i"),
                           {"i": uid}).one()  # fmt: skip
    assert row == (True, False)
    assert make_user(
        client.engine, "ivanov", "operator", must_change_password=False
    )  # логин свободен


def test_delete_user_guards(admin, client):
    me = next(u for u in admin.get("/api/users").json() if u["login"] == "boss")
    assert admin.delete(f"/api/users/{me['id']}").status_code == 409  # себя нельзя
    assert admin.delete("/api/users/999999").status_code == 404
