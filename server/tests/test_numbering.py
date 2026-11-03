import pytest

from tests.helpers import PASSWORD, login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk_range(c, a="100", b="199", **kw):
    r = c.post("/api/ranges", json={"range_start": a, "range_end": b, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def mk_ext(c, number, name="Тест", **kw):
    r = c.post("/api/extensions", json={"number": number, "name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_ranges_counters_and_overlap(admin):
    r = mk_range(admin, purpose="Цех")
    assert r["size"] == 100 and r["used"] == 0 and r["free"] == 100 and r["next_free"] == "100"
    mk_ext(admin, "100")
    mk_ext(admin, "101")
    got = admin.get("/api/ranges").json()[0]
    assert got["used"] == 2 and got["next_free"] == "102"
    assert (
        admin.post("/api/ranges", json={"range_start": "150", "range_end": "250"}).status_code
        == 409
    )
    assert (
        admin.post("/api/ranges", json={"range_start": "300", "range_end": "20"}).status_code == 422
    )
    assert (
        admin.post("/api/ranges", json={"range_start": "3", "range_end": "20"}).status_code == 422
    )
    assert (
        admin.post("/api/ranges", json={"range_start": "a1", "range_end": "20"}).status_code == 422
    )
    mk_range(admin, "200", "299")  # соседний — можно


def test_extension_must_be_in_range(admin):
    mk_range(admin)
    r = admin.post("/api/extensions", json={"number": "500", "name": "Вне плана"})
    assert r.status_code == 422
    mk_range(admin, "500", "599")  # диапазон можно добавить в любое время
    mk_ext(admin, "500")


def test_extension_crud_soft_delete_and_secret(admin):
    mk_range(admin)
    e = mk_ext(admin, "110", "Иванов")
    assert len(e["sip_password"]) == 20 and e["max_registrations"] == 5
    assert admin.post("/api/extensions", json={"number": "110", "name": "Дубль"}).status_code == 409
    assert (
        admin.get(f"/api/extensions/{e['id']}/secret").json()["sip_password"] == e["sip_password"]
    )
    new = admin.post(f"/api/extensions/{e['id']}/secret").json()["sip_password"]
    assert new != e["sip_password"]
    r = admin.put(
        f"/api/extensions/{e['id']}", json={"number": "110", "name": "Петров", "status": "disabled"}
    )
    assert r.json()["name"] == "Петров" and r.json()["status"] == "disabled"
    assert (
        admin.put(f"/api/extensions/{e['id']}", json={"number": "111", "name": "x"}).status_code
        == 422
    )
    assert "sip_password" not in r.json()
    assert admin.delete(f"/api/extensions/{e['id']}").status_code == 200
    assert admin.get("/api/extensions").json() == []
    assert admin.get(f"/api/extensions/{e['id']}/secret").status_code == 404
    mk_ext(admin, "110", "Снова")  # удалённый номер можно выдать заново
    with admin.engine.connect() as c:
        import sqlalchemy as sa

        assert (
            c.scalar(
                sa.text("select count(*) from audit_log where action='extension_secret_viewed'")
            )
            == 1
        )
        stored = c.scalar(sa.text("select secret_value from extension_secrets limit 1"))
        assert stored != new and stored.startswith("gAAAA")


def test_range_delete_and_shrink_guard(admin):
    r = mk_range(admin)
    e = mk_ext(admin, "150")
    assert admin.delete(f"/api/ranges/{r['id']}").status_code == 409
    shrink = {"range_start": "160", "range_end": "199"}
    assert admin.put(f"/api/ranges/{r['id']}", json=shrink).status_code == 409
    assert admin.get("/api/ranges").json()[0]["range_start"] == "100"  # откат
    grow = {"range_start": "100", "range_end": "299"}
    assert admin.put(f"/api/ranges/{r['id']}", json=grow).status_code == 200
    admin.delete(f"/api/extensions/{e['id']}")
    assert admin.delete(f"/api/ranges/{r['id']}").status_code == 200


def test_list_filters(admin):
    mk_range(admin)
    p = admin.post("/api/profiles", json={"name": "Город"}).json()
    mk_ext(admin, "101", "Анна", profile_id=p["id"])
    mk_ext(admin, "102", "Борис")
    assert [x["number"] for x in admin.get("/api/extensions", params={"q": "ан"}).json()] == ["101"]
    assert [
        x["number"] for x in admin.get("/api/extensions", params={"profile_id": p["id"]}).json()
    ] == ["101"]
    assert len(admin.get("/api/extensions").json()) == 2


def test_profiles_matrix_and_check(admin):
    mk_range(admin)
    dirs = {d["name"]: d for d in admin.get("/api/directions").json()}
    city, intl = dirs["Город"], dirs["Международные"]
    internal = dirs["Внутренние"]
    assert (
        admin.put(
            f"/api/directions/{city['id']}", json={"name": "Город", "prefixes": ["8"]}
        ).status_code
        == 200
    )
    admin.put(f"/api/directions/{intl['id']}", json={"name": "Международные", "prefixes": ["810"]})
    p = admin.post("/api/profiles", json={"name": "Город", "max_call_seconds": 600}).json()
    admin.put(
        f"/api/profiles/{p['id']}/matrix",
        json={"cells": {internal["id"]: True, city["id"]: True, intl["id"]: False}},
    )
    mk_ext(admin, "101", profile_id=p["id"])
    mk_ext(admin, "102")  # без профиля
    chk = lambda a, b: admin.get("/api/dial/check", params={"caller": a, "dialled": b}).json()  # noqa: E731
    assert chk("101", "102")["allowed"] is True and chk("101", "102")["direction"] == "Внутренние"
    assert chk("101", "89170001122")["allowed"] is True
    assert chk("101", "810123456")["allowed"] is False  # длиннейший префикс — международные
    assert chk("101", "5551")["allowed"] is False and chk("101", "5551")["direction"] is None
    assert chk("102", "101")["allowed"] is True  # без профиля — только внутренние
    assert chk("102", "89170001122")["allowed"] is False
    assert chk("999", "101")["allowed"] is False
    # исключения: для всех — всегда разрешено; для профиля — запрещено, длиннее побеждает
    x = admin.post("/api/exceptions", json={"pattern": "911", "allow": True}).json()
    assert chk("102", "911")["allowed"] is True
    admin.post("/api/exceptions", json={"pattern": "8800", "allow": False, "profile_id": p["id"]})
    assert chk("101", "88001234567")["allowed"] is False
    assert admin.post("/api/exceptions", json={"pattern": "911", "allow": True}).status_code == 409
    assert admin.delete(f"/api/exceptions/{x['id']}").status_code == 200
    assert chk("102", "911")["allowed"] is False


def test_group_profile_is_strictest(admin):
    mk_range(admin)
    d = {x["name"]: x["id"] for x in admin.get("/api/directions").json()}
    admin.put(f"/api/directions/{d['Город']}", json={"name": "Город", "prefixes": ["8"]})
    a = admin.post("/api/profiles", json={"name": "А"}).json()["id"]
    b = admin.post("/api/profiles", json={"name": "Б"}).json()["id"]
    admin.put(f"/api/profiles/{a}/matrix", json={"cells": {d["Город"]: True}})
    admin.put(f"/api/profiles/{b}/matrix", json={"cells": {d["Город"]: False}})
    g1 = admin.post("/api/groups", json={"name": "Цех", "profile_id": a}).json()["id"]
    g2 = admin.post("/api/groups", json={"name": "Склад", "profile_id": b}).json()["id"]
    e = mk_ext(admin, "101", group_ids=[g1])
    q = {"caller": "101", "dialled": "89170000000"}
    assert admin.get("/api/dial/check", params=q).json()["allowed"] is True
    admin.put(
        f"/api/extensions/{e['id']}", json={"number": "101", "name": "Тест", "group_ids": [g1, g2]}
    )
    assert admin.get("/api/dial/check", params=q).json()["allowed"] is False
    # собственный профиль номера важнее групп
    admin.put(
        f"/api/extensions/{e['id']}",
        json={"number": "101", "name": "Тест", "group_ids": [g1, g2], "profile_id": a},
    )
    assert admin.get("/api/dial/check", params=q).json()["allowed"] is True


def test_profile_delete_guard_and_groups(admin):
    mk_range(admin)
    p = admin.post("/api/profiles", json={"name": "П"}).json()
    assert admin.post("/api/profiles", json={"name": "П"}).status_code == 409
    g = admin.post("/api/groups", json={"name": "Отдел", "profile_id": p["id"]}).json()
    assert admin.delete(f"/api/profiles/{p['id']}").status_code == 409
    child = admin.post("/api/groups", json={"name": "Подотдел", "parent_id": g["id"]}).json()
    assert (
        admin.put(
            f"/api/groups/{g['id']}", json={"name": "Отдел", "parent_id": child["id"]}
        ).status_code
        == 422
    )
    assert admin.delete(f"/api/groups/{g['id']}").status_code == 409
    assert admin.delete(f"/api/groups/{child['id']}").status_code == 200
    assert admin.delete(f"/api/groups/{g['id']}").status_code == 200
    assert admin.delete(f"/api/profiles/{p['id']}").status_code == 200


def test_csv_roundtrip(admin):
    mk_range(admin)
    p = admin.post("/api/profiles", json={"name": "Город"}).json()
    csv_text = "number;name;profile;groups\n101;Анна;Город;\n102;Борис;;\n999;Вне;;\n103;Вера;Нет такого;\n"
    r = admin.post("/api/extensions-import", json={"csv": csv_text}).json()
    assert r["created"] == ["101", "102"]
    assert {e["line"] for e in r["errors"]} == {4, 5}
    out = admin.get("/api/extensions-export.csv")
    assert out.status_code == 200 and "101;Анна;Город" in out.text
    assert p["id"]


def test_requires_permission(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    assert login(client, "op", PASSWORD).status_code == 200
    assert client.get("/api/extensions").status_code == 403
    assert client.get("/api/ranges").status_code == 403
    assert client.get("/api/dial/check", params={"caller": "1", "dialled": "2"}).status_code == 403
    client.cookies.clear()
    assert client.get("/api/profiles").status_code == 401
