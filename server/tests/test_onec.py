# ruff: noqa: F811
import pytest

from nodus import onec_service as oc
from tests.helpers import login, make_user
from tests.test_media import admin, mk_ext  # noqa: F401

ITEMS = [
    {
        "Ref_Key": "a1",
        "Description": "Иванов Иван",
        "Должность": "Инженер",
        "Подразделение": "ОИТ",
        "Телефон": "1001",
        "Мобильный": "+7 912 000-00-00",
        "Почта": "ivanov@corp.local",
        "ДатаУвольнения": "0001-01-01T00:00:00",
    },
    {
        "Ref_Key": "a2",
        "Description": "Петров Пётр",
        "Должность": "Слесарь",
        "Подразделение": "Цех 1",
        "Телефон": "",
        "Мобильный": "",
        "Почта": "bad",
        "ДатаУвольнения": "2026-09-30T00:00:00",
    },
]


@pytest.fixture()
def onec(admin, monkeypatch):
    state = {"items": ITEMS, "urls": []}

    def fake(url, user, password, verify):
        state["urls"].append(url)
        return {"value": state["items"]}

    monkeypatch.setattr(oc, "_http", fake)
    for k, v in {
        "onec.url": "https://1c.corp.local/zup/odata/standard.odata",
        "onec.user": "reader",
    }.items():
        assert admin.put(f"/api/settings/{k}", json={"value": v}).status_code == 200, k
    assert admin.put("/api/onec/password", json={"password": "pw"}).status_code == 200
    admin.state = state
    return admin


def test_preview_import_and_dismissed(onec):
    mk_ext(onec, "1001", "Иванов")
    assert onec.post("/api/onec/test").json()["count"] == 2
    p = onec.post("/api/onec/preview").json()
    assert p["total"] == 2 and p["new"] == 2 and p["dismissed"] == 1
    res = onec.post("/api/onec/import").json()
    assert res["new"] == 2
    rows = {e["full_name"]: e for e in onec.get("/api/directory").json()}
    assert rows["Иванов Иван"]["number"] == "1001"
    assert rows["Иванов Иван"]["email"] == "ivanov@corp.local"
    assert rows["Иванов Иван"]["status"] == "active"
    pet = rows["Петров Пётр"]
    assert pet["status"] == "dismissed" and pet["show_on_phones"] is False
    assert pet["dismissed_at"]
    assert onec.post("/api/onec/import").json()["updated"] == 0  # повтор ничего не меняет
    assert onec.get("/api/onec/status").json()["last_sync"]["total"] == 2


def test_rehire_and_missing(onec):
    onec.post("/api/onec/import")
    items = [dict(ITEMS[0]), dict(ITEMS[1], ДатаУвольнения="0001-01-01T00:00:00")]
    onec.state["items"] = items[1:]
    onec.put("/api/settings/onec.remove_missing", json={"value": True})
    res = onec.post("/api/onec/import").json()
    assert res["removed"] == 1 and res["updated"] == 1
    rows = {e["full_name"]: e for e in onec.get("/api/directory").json()}
    assert rows["Петров Пётр"]["status"] == "active" and "Иванов Иван" not in rows


def test_file_import_and_scopes(onec):
    csv_text = (
        "ФИО;Должность;Подразделение;Телефон;Почта;Дата увольнения\n"
        "Сидоров С.;Мастер;Цех 2;;sid@corp.local;\n"
        "Орлов О.;Токарь;Цех 2;;;01.10.2026\n"
    )
    p = onec.post("/api/onec/file", json={"csv": csv_text}).json()
    assert p["new"] == 2 and p["dismissed"] == 1
    assert onec.post("/api/onec/file", json={"csv": csv_text, "apply": True}).json()["new"] == 2
    assert onec.post("/api/onec/file", json={"csv": csv_text, "apply": True}).json()["new"] == 0
    assert onec.post("/api/onec/file", json={"csv": "x;y\n1;2"}).status_code == 422


def test_errors_validation_and_rights(admin):
    r = admin.post("/api/onec/test").json()
    assert r["ok"] is False and "адрес" in r["message"].lower()
    assert admin.put("/api/settings/onec.url", json={"value": "ftp://x"}).status_code == 422
    assert admin.put("/api/settings/onec.entity", json={"value": "a b;c"}).status_code == 422
    assert admin.put("/api/settings/onec.sync_hours", json={"value": 9999}).status_code == 422
    admin.put("/api/settings/onec.url", json={"value": "https://1c.local/odata"})
    assert "пароль" in admin.post("/api/onec/test").json()["message"].lower()
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "oper").status_code == 200
    assert admin.post("/api/onec/test").status_code == 403


def test_manual_status_and_email(admin):
    r = admin.post("/api/directory", json={"full_name": "Тестов Т.", "email": "t@corp.local"})
    assert r.status_code == 201 and r.json()["email"] == "t@corp.local"
    eid = r.json()["id"]
    r = admin.put(
        f"/api/directory/{eid}",
        json={"full_name": "Тестов Т.", "status": "dismissed", "show_on_phones": True},
    )
    assert r.json()["status"] == "dismissed" and r.json()["show_on_phones"] is False
    assert admin.post("/api/directory", json={"full_name": "Х", "email": "нет"}).status_code == 422
