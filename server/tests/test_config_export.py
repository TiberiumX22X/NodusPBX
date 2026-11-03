# ruff: noqa: F811
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import config_service as cs
from nodus import security
from nodus.models import Extension, ExtensionSecret
from tests.helpers import login, make_user
from tests.test_media import admin, mk_ext  # noqa: F401

PASS = "кодовая фраза 123"


def export(c, phrase=PASS):
    r = c.post("/api/config/export", json={"passphrase": phrase})
    assert r.status_code == 200, r.text
    return r.content


def do_import(c, blob, confirm=False, phrase=PASS):
    return c.post(f"/api/config/import?confirm={'true' if confirm else 'false'}", content=blob,
                  headers={"X-Passphrase": quote(phrase),
                           "Content-Type": "application/octet-stream"})  # fmt: skip


def test_file_is_encrypted_and_has_secrets_plain_inside(admin):
    mk_ext(admin, "1001", "Иванов")
    blob = export(admin)
    assert blob.startswith(cs.MAGIC)
    assert "Иванов".encode() not in blob
    data = cs.unseal(blob, PASS)
    assert data["sections"]["extensions"][0]["number"] == "1001"
    with Session(admin.engine) as db:
        enc = db.scalar(select(ExtensionSecret.secret_value))
    sec = data["sections"]["extension_secrets"][0]["secret_value"]
    assert sec == security.decrypt(enc) and sec != enc
    assert "settings" in data and not any(k.startswith("network.") for k in data["settings"])


def test_bad_passphrase_and_garbage(admin):
    blob = export(admin)
    assert do_import(admin, blob, phrase="другая фраза 999").status_code == 422
    assert do_import(admin, b"not a config").status_code == 422
    assert admin.post("/api/config/export", json={"passphrase": "short"}).status_code == 422


def test_roundtrip_replaces_configuration(admin):
    a = mk_ext(admin, "1001", "Иванов")
    admin.put(f"/api/extensions/{a['id']}", json={"name": "Иванов И."})
    blob = export(admin)
    # меняем станцию: добавляем лишний 1002
    mk_ext(admin, "1002", "Лишний")
    admin.put("/api/settings/quality.loss_pct", json={"value": 9})
    r = do_import(admin, blob)
    assert r.status_code == 200 and r.json()["applied"] is False
    ext_line = next(s for s in r.json()["sections"] if s["section"] == "extensions")
    assert ext_line["file"] == 1 and ext_line["current"] == 2
    with Session(admin.engine) as db:
        assert db.query(Extension).count() == 2  # предпросмотр ничего не меняет
    r = do_import(admin, blob, confirm=True)
    assert r.status_code == 200 and r.json()["applied"] is True, r.text
    with Session(admin.engine) as db:
        nums = list(db.scalars(select(Extension.number)))
        assert nums == ["1001"]
        sec = db.scalar(select(ExtensionSecret.secret_value))
        assert security.decrypt(sec)  # перешифровано ключом станции
    assert admin.get("/api/settings").status_code == 200
    # после загрузки можно создавать новые записи (счётчики id сброшены)
    mk_ext(admin, "1003", "Новый")


def test_requires_permission(admin):
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "oper").status_code == 200
    assert admin.post("/api/config/export", json={"passphrase": PASS}).status_code == 403
    assert do_import(admin, b"x").status_code == 403


def test_roundtrip_with_groups_trunk_queue(admin):
    g = admin.post("/api/groups", json={"name": "Бухгалтерия"}).json()
    e = mk_ext(admin, "1001", "Иванов")
    admin.post(
        "/api/trunks",
        json={
            "name": "Провайдер",
            "host": "10.1.1.1",
            "port": 5070,
            "transport": "tcp",
            "auth_user": "u",
            "auth_password": "секрет-1",
        },
    )
    admin.post(
        "/api/queues",
        json={"number": "1400", "name": "Поддержка", "members": [{"extension_id": e["id"]}]},
    )
    admin.post("/api/ring-groups", json={"number": "1500", "name": "Отдел", "members": [e["id"]]})
    blob = export(admin)
    data = cs.unseal(blob, PASS)
    assert data["sections"]["trunks"][0]["auth_password_encrypted"] == "секрет-1"
    admin.delete(f"/api/groups/{g['id']}")
    r = do_import(admin, blob, confirm=True)
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["groups"] == len(data["sections"]["groups"])
    assert r.json()["counts"]["call_queue_members"] == 1
    assert admin.get("/api/trunks").status_code == 200
    assert [x["name"] for x in admin.get("/api/groups").json()].count("Бухгалтерия") == 1
