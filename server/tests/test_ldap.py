# ruff: noqa: F811
import pytest
from ldap3 import MOCK_SYNC, Connection, Server
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import ldap_service as ls
from nodus.models import DirectoryEntry
from tests.helpers import login, make_user
from tests.test_media import admin, mk_ext  # noqa: F401

PEOPLE = {
    "cn=ivanov,ou=staff,o=test": {
        "objectClass": "person",
        "cn": "ivanov",
        "displayName": "Иванов Иван",
        "title": "Инженер",
        "department": "ОИТ",
        "telephoneNumber": "1001",
        "mobile": "+7 912 000-00-00",
    },
    "cn=petrova,ou=staff,o=test": {
        "objectClass": "person",
        "cn": "petrova",
        "displayName": "Петрова Анна",
        "title": "Бухгалтер",
        "department": "Бухгалтерия",
        "telephoneNumber": "+7 3476 25-10-02",
        "mobile": "не номер",
    },
    "cn=nobody,ou=staff,o=test": {"objectClass": "person", "cn": "nobody"},
}


def make_conn(people=None):
    server = Server("fake")
    conn = Connection(server, user="cn=svc,o=test", password="pw", client_strategy=MOCK_SYNC)
    for dn, attrs in (people or PEOPLE).items():
        conn.strategy.add_entry(dn, attrs)
    conn.strategy.add_entry("cn=svc,o=test", {"userPassword": "pw", "objectClass": "person"})
    assert conn.bind()
    return conn


@pytest.fixture()
def ldap(admin, monkeypatch):
    state = {"people": PEOPLE}
    monkeypatch.setattr(ls, "_factory", lambda db: make_conn(state["people"]))
    for k, v in {
        "ldap.base_dn": "ou=staff,o=test",
        "ldap.filter": "(objectClass=person)",
        "ldap.host": "dc1.test.local",
        "ldap.bind_dn": "cn=svc,o=test",
    }.items():
        assert admin.put(f"/api/settings/{k}", json={"value": v}).status_code == 200, k
    admin.state = state
    return admin


def test_check_preview_and_import(ldap):
    mk_ext(ldap, "1001", "Иванов")
    r = ldap.post("/api/ldap/test").json()
    assert r["ok"] is True and r["count"] == 3  # запись без displayName берёт cn
    p = ldap.post("/api/ldap/preview").json()
    assert p["total"] == 3 and p["new"] == 3 and p["updated"] == 0
    ivan = next(x for x in p["sample_new"] if x["full_name"] == "Иванов Иван")
    assert ivan["number"] == "1001"
    res = ldap.post("/api/ldap/import").json()
    assert res["new"] == 3
    rows = {e["full_name"]: e for e in ldap.get("/api/directory").json()}
    assert rows["Иванов Иван"]["number"] == "1001" and rows["Иванов Иван"]["department"] == "ОИТ"
    assert rows["Петрова Анна"]["mobile"] is None  # мусор вместо номера отброшен
    assert rows["Петрова Анна"]["number"] is None  # такого добавочного нет
    again = ldap.post("/api/ldap/import").json()
    assert again["new"] == 0 and again["updated"] == 0
    assert ldap.get("/api/ldap/status").json()["last_sync"]["new"] == 0


def test_update_and_remove_missing(ldap):
    ldap.post("/api/ldap/import")
    changed = {k: dict(v) for k, v in PEOPLE.items()}
    changed["cn=ivanov,ou=staff,o=test"]["title"] = "Ведущий инженер"
    del changed["cn=petrova,ou=staff,o=test"]
    ldap.state["people"] = changed
    p = ldap.post("/api/ldap/preview").json()
    assert p["updated"] == 1 and p["missing"] == 1 and p["remove_missing"] is False
    ldap.post("/api/ldap/import")
    names = {e["full_name"]: e for e in ldap.get("/api/directory").json()}
    assert names["Иванов Иван"]["position"] == "Ведущий инженер" and "Петрова Анна" in names
    ldap.put("/api/settings/ldap.remove_missing", json={"value": True})
    res = ldap.post("/api/ldap/import").json()
    assert res["removed"] == 1
    assert "Петрова Анна" not in {e["full_name"] for e in ldap.get("/api/directory").json()}


def test_manual_fields_survive(ldap):
    ldap.post("/api/ldap/import")
    with Session(ldap.engine) as db:
        e = db.scalar(select(DirectoryEntry).where(DirectoryEntry.full_name == "Иванов Иван"))
        e.show_on_phones = False
        db.commit()
    ldap.post("/api/ldap/import")
    with Session(ldap.engine) as db:
        assert (
            db.scalar(
                select(DirectoryEntry.show_on_phones).where(
                    DirectoryEntry.full_name == "Иванов Иван"
                )
            )
            is False
        )


def test_errors_are_readable(admin):
    # без подмены соединения: пустые настройки
    r = admin.post("/api/ldap/test").json()
    assert r["ok"] is False and "адрес" in r["message"].lower()
    admin.put("/api/settings/ldap.host", json={"value": "dc1.test.local"})
    admin.put("/api/settings/ldap.bind_dn", json={"value": "svc@test.local"})
    assert "пароль" in admin.post("/api/ldap/test").json()["message"].lower()
    assert admin.post("/api/ldap/preview").status_code == 422
    assert admin.put("/api/ldap/password", json={"password": "секрет"}).json() == {
        "has_password": True
    }
    assert admin.get("/api/ldap/status").json()["has_password"] is True
    assert "соединени" in admin.post("/api/ldap/test").json()["message"].lower()


def test_settings_validation_and_permissions(admin):
    assert admin.put("/api/settings/ldap.security", json={"value": "ssl"}).status_code == 422
    assert admin.put("/api/settings/ldap.port", json={"value": 70000}).status_code == 422
    assert admin.put("/api/settings/ldap.host", json={"value": "bad host!"}).status_code == 422
    assert admin.put("/api/settings/ldap.attr_name", json={"value": "bad attr"}).status_code == 422
    assert admin.put("/api/settings/ldap.filter", json={"value": "(((broken"}).status_code == 422
    assert (
        admin.put("/api/settings/ldap.filter", json={"value": "(objectClass=person)"}).status_code
        == 200
    )
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "oper").status_code == 200
    assert admin.post("/api/ldap/test").status_code == 403
    assert admin.put("/api/ldap/password", json={"password": "x"}).status_code == 403


def test_email_and_disabled_account_mark_dismissed(ldap):
    people = {k: dict(v) for k, v in PEOPLE.items()}
    people["cn=ivanov,ou=staff,o=test"]["mail"] = "ivanov@corp.local"
    people["cn=petrova,ou=staff,o=test"]["userAccountControl"] = "514"  # отключена
    ldap.state["people"] = people
    assert ldap.post("/api/ldap/preview").json()["dismissed"] == 1
    ldap.post("/api/ldap/import")
    rows = {e["full_name"]: e for e in ldap.get("/api/directory").json()}
    assert rows["Иванов Иван"]["email"] == "ivanov@corp.local"
    assert rows["Петрова Анна"]["status"] == "dismissed"
    assert rows["Петрова Анна"]["show_on_phones"] is False
