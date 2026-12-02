import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from nodus.main import app as portal_app
from nodus.provision_app import app
from tests.helpers import PASSWORD, login, login_admin, make_user

TEMPLATE = (
    "user={{ number }}\nname={{ display_name }}\npass={{ sip_password }}\n"
    "srv={{ sip_server }}:{{ sip_port }}\n"
    "{% for k in keys %}\nkey{{ k.n }}={{ k.number }}/{{ k.label or '-' }}\n{% endfor %}"
)


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


@pytest.fixture()
def phone_net(admin):
    """Клиент «телефон»: другой адрес, без входа в портал."""
    return TestClient(app, client=("192.168.1.50", 5000))


def set_setting(c, key, value):
    r = c.put("/api/settings", json={"values": {key: value}})
    assert r.status_code == 200, r.text


def mk_model(c, **kw):
    body = {"name": "Тест T31", "key_count": 3, "template_body": TEMPLATE, **kw}
    r = c.post("/api/phone-models", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def mk_ext(c, number="1001", name="Иванов"):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def test_model_validation_and_examples(admin):
    assert admin.get("/api/phone-models/examples").json()[0]["vendor"] == "Yealink"
    bad = admin.post("/api/phone-models", json={"name": "A", "template_body": "{{ nope }}"})
    assert bad.status_code == 422 and "Ошибка шаблона" in bad.json()["detail"]
    assert (
        admin.post("/api/phone-models", json={"name": "A", "template_body": "{% if %}"}).status_code
        == 422
    )
    for pattern in ("config.cfg", "../{mac}.cfg", "{mac}/x.cfg", "{foo}{mac}.cfg"):
        r = admin.post("/api/phone-models", json={"name": "A", "file_name_pattern": pattern})
        assert r.status_code == 422, pattern
    m = mk_model(admin)
    assert admin.post("/api/phone-models", json={"name": "Тест T31"}).status_code == 409
    prev = admin.post("/api/phone-models/preview", json={**m, "key_count": 2}).json()
    assert prev["file_name"] == "001565aa0001.cfg" and "key2=1002/Кнопка 2" in prev["text"]
    assert "key3" not in prev["text"]
    ex = admin.get("/api/phone-models/examples").json()[0]
    ok = admin.post("/api/phone-models/preview", json=ex)
    assert ok.status_code == 200 and "account.1.password" in ok.json()["text"]


def test_template_sandbox_blocks_code_access(admin):
    r = admin.post(
        "/api/phone-models/preview",
        json={"name": "X", "template_body": "{{ ''.__class__.__mro__ }}"},
    )
    assert r.status_code == 422


def test_device_rules(admin):
    m = mk_model(admin)
    e = mk_ext(admin)
    r = admin.post(
        "/api/devices",
        json={"mac": "00-15-65-AA-00-01", "model_id": m["id"], "extension_id": e["id"]},
    )
    assert r.status_code == 201 and r.json()["mac"] == "00:15:65:AA:00:01"
    assert r.json()["state"] == "assigned"
    dup = admin.post("/api/devices", json={"mac": "001565aa0001", "model_id": m["id"]})
    assert dup.status_code == 409
    assert admin.post("/api/devices", json={"mac": "zz", "model_id": m["id"]}).status_code == 422
    too_many = {
        "mac": "001565aa0002",
        "model_id": m["id"],
        "keys": [{"position": 4, "number": "1002"}],
    }
    assert admin.post("/api/devices", json=too_many).status_code == 422
    pending = admin.post("/api/devices", json={"mac": "001565aa0003", "model_id": m["id"]}).json()
    assert pending["state"] == "pending"
    assert len(admin.get("/api/devices", params={"state": "pending"}).json()) == 1
    assert [d["mac"] for d in admin.get("/api/devices", params={"q": "aa:00:03"}).json()] == [
        "00:15:65:AA:00:03"
    ]
    assert admin.delete(f"/api/phone-models/{m['id']}").status_code == 409
    # предел регистраций номера
    admin.put("/api/settings", json={"values": {"extensions.default_max_registrations": 1}})
    e2 = mk_ext(admin, "1002", "Петров")
    d1 = admin.post(
        "/api/devices", json={"mac": "001565aa0010", "model_id": m["id"], "extension_id": e2["id"]}
    )
    assert d1.status_code == 201
    d2 = admin.post(
        "/api/devices", json={"mac": "001565aa0011", "model_id": m["id"], "extension_id": e2["id"]}
    )
    assert d2.status_code == 409
    assert admin.delete(f"/api/devices/{pending['id']}").status_code == 200
    again = admin.post("/api/devices", json={"mac": "001565aa0003", "model_id": m["id"]})
    assert again.status_code == 201  # удалённый MAC можно завести заново


def test_correct_mac_preserves_assignment_keys_and_moves_provisioning(admin, phone_net):
    from sqlalchemy.orm import Session

    from nodus.models import AuditLog

    set_setting(admin, "provisioning.sip_server", "pbx.local")
    m, e = mk_model(admin), mk_ext(admin)
    profile = admin.post("/api/phone-workspace/profiles", json={"name": "Офис"}).json()
    original = "001565aa0001"
    d = admin.post(
        "/api/devices",
        json={
            "mac": original,
            "model_id": m["id"],
            "extension_id": e["id"],
            "note": "Сохранить",
            "keys": [{"position": 1, "number": "1002", "label": "Коллега", "mode": "blf"}],
            "params": {"brightness": 45},
            "profile_id": profile["id"],
        },
    ).json()
    assert phone_net.get(f"/prov/{original}.cfg").status_code == 200
    body = {**d, "mac": "00-15-65-AA-00-09", "expected_mac": original}
    r = admin.put(f"/api/devices/{d['id']}", json=body)
    assert r.status_code == 200, r.text
    changed = r.json()
    assert changed["id"] == d["id"] and changed["mac"] == "00:15:65:AA:00:09"
    assert changed["extension_id"] == e["id"] and changed["keys"] == d["keys"]
    assert changed["note"] == "Сохранить" and changed["params"] == {"brightness": 45}
    assert changed["profile_id"] == profile["id"]
    assert changed["last_ip"] is None and changed["last_fetch_at"] is None
    assert phone_net.get(f"/prov/{original}.cfg").status_code == 404
    assert phone_net.get("/prov/001565aa0009.cfg").status_code == 200
    # A stale editor cannot change the MAC back or overwrite the corrected record.
    assert (
        admin.put(f"/api/devices/{d['id']}", json={**d, "expected_mac": original}).status_code
        == 409
    )
    with Session(admin.engine) as db:
        audit = db.scalar(
            sa.select(AuditLog)
            .where(AuditLog.action == "device_changed")
            .order_by(AuditLog.id.desc())
        )
        assert audit.details["old_mac"] == original
        assert audit.details["mac"] == "001565aa0009"


def test_correct_mac_rejects_duplicates_invalid_input_and_preserves_original(admin):
    m = mk_model(admin)
    a = admin.post("/api/devices", json={"mac": "001565aa0001", "model_id": m["id"]}).json()
    admin.post("/api/devices", json={"mac": "001565aa0002", "model_id": m["id"]})
    url = f"/api/devices/{a['id']}"
    assert (
        admin.put(url, json={**a, "mac": "001565aa0002", "expected_mac": a["mac"]}).status_code
        == 409
    )
    assert admin.put(url, json={**a, "mac": "invalid", "expected_mac": a["mac"]}).status_code == 422
    assert admin.put(url, json={**a, "mac": "001565aa0003"}).status_code == 422
    assert (
        next(d for d in admin.get("/api/devices").json() if d["id"] == a["id"])["mac"] == a["mac"]
    )


def test_config_needs_server_and_is_audited(admin):
    m = mk_model(admin)
    e = mk_ext(admin)
    d = admin.post(
        "/api/devices",
        json={
            "mac": "001565aa0001",
            "model_id": m["id"],
            "extension_id": e["id"],
            "keys": [
                {"position": 1, "number": "1002", "label": "Склад"},
                {"position": 2, "number": "1003"},
            ],
        },
    ).json()
    r = admin.get(f"/api/devices/{d['id']}/config")
    assert r.status_code == 409 and "SIP-сервера" in r.json()["detail"]
    set_setting(admin, "provisioning.sip_server", "pbx.local")
    got = admin.get(f"/api/devices/{d['id']}/config").json()
    assert got["file_name"] == "001565aa0001.cfg"
    text = got["text"]
    assert "user=1001" in text and "pass=" + e["sip_password"] in text
    assert "srv=pbx.local:5060" in text and "key1=1002/Склад" in text and "key2=1003/-" in text
    with admin.engine.connect() as c:
        assert (
            c.scalar(sa.text("select count(*) from audit_log where action='device_config_viewed'"))
            == 1
        )


def test_provisioning_fetch(admin, phone_net):
    assert admin.get("/prov/cfg_001565AA0001.txt").status_code == 404
    assert phone_net.get("/api/settings").status_code == 404
    assert phone_net.get("/openapi.json").status_code == 404
    set_setting(admin, "provisioning.sip_server", "pbx.local")
    m = mk_model(admin, file_name_pattern="cfg_{MAC}.txt")
    e = mk_ext(admin)
    d = admin.post(
        "/api/devices", json={"mac": "001565aa0001", "model_id": m["id"], "extension_id": e["id"]}
    ).json()
    r = phone_net.get(
        "/prov/cfg_001565AA0001.txt", headers={"user-agent": "Yealink SIP-T31P 124.86.0.15"}
    )
    assert r.status_code == 200 and "pass=" + e["sip_password"] in r.text
    assert phone_net.get("/prov/cfg_001565aa0001.txt").status_code == 200  # регистр не важен
    assert phone_net.get("/prov/001565aa0001.cfg").status_code == 404  # не то имя файла
    assert phone_net.get("/prov/cfg_001565AA9999.txt").status_code == 404
    listed = admin.get("/api/devices").json()[0]
    assert listed["last_ip"] == "192.168.1.50" and listed["firmware"] == "124.86.0.15"
    assert listed["last_fetch_at"]
    # не разрешённая сеть
    outside = TestClient(app, client=("8.8.8.8", 1))
    assert outside.get("/prov/cfg_001565AA0001.txt").status_code == 403
    set_setting(admin, "provisioning.allowed_networks", ["8.8.8.0/24"])
    assert outside.get("/prov/cfg_001565AA0001.txt").status_code == 200
    assert phone_net.get("/prov/cfg_001565AA0001.txt").status_code == 403
    bad = admin.put(
        "/api/settings", json={"values": {"provisioning.allowed_networks": ["не сеть"]}}
    )
    assert bad.status_code == 422
    set_setting(admin, "provisioning.allowed_networks", ["192.168.0.0/16"])
    set_setting(admin, "provisioning.enabled", False)
    assert phone_net.get("/prov/cfg_001565AA0001.txt").status_code == 404
    set_setting(admin, "provisioning.enabled", True)
    admin.put(f"/api/devices/{d['id']}", json={"mac": "001565aa0001", "model_id": m["id"]})
    assert phone_net.get("/prov/cfg_001565AA0001.txt").status_code == 409  # без номера


def test_directory_crud_and_phone_view(admin, phone_net):
    mk_ext(admin, "1001", "Иванов")
    mk_ext(admin, "1002", "Петрова")
    a = admin.post(
        "/api/directory",
        json={
            "full_name": "Иванов А. П.",
            "department": "Цех 1",
            "number": "1001",
            "mobile": "8-912-100-10-01",
        },
    )
    assert a.status_code == 201, a.text
    assert (
        admin.post("/api/directory", json={"full_name": "Х", "number": "9999"}).status_code == 422
    )
    assert admin.post("/api/directory", json={"full_name": "Х", "mobile": "abc"}).status_code == 422
    b = admin.post(
        "/api/directory",
        json={"full_name": "Петрова Е. С.", "number": "1002", "substitute_id": a.json()["id"]},
    ).json()
    assert b["substitute"] == "Иванов А. П."
    self_sub = admin.put(
        f"/api/directory/{b['id']}",
        json={"full_name": "Петрова Е. С.", "number": "1002", "substitute_id": b["id"]},
    )
    assert self_sub.status_code == 422
    xml = phone_net.get("/prov/directory.xml")
    assert xml.status_code == 200
    assert xml.text.index("Иванов") < xml.text.index("Петрова")
    assert "<Telephone>1002</Telephone>" in xml.text
    admin.put(
        f"/api/directory/{b['id']}",
        json={"full_name": "Петрова Е. С.", "number": "1002", "show_on_phones": False},
    )
    assert "Петрова" not in phone_net.get("/prov/directory.xml").text
    assert phone_net.get("/prov/directory.csv").text.strip() == "Иванов А. П.;1001"
    assert [
        r["full_name"] for r in admin.get("/api/directory", params={"department": "Цех 1"}).json()
    ] == ["Иванов А. П."]
    assert admin.delete(f"/api/directory/{a.json()['id']}").status_code == 200
    assert "Иванов" not in phone_net.get("/prov/directory.xml").text


def test_directory_csv_roundtrip(admin):
    mk_ext(admin, "1001", "Иванов")
    text = (
        "full_name;position;department;number;mobile;substitute;show\n"
        "Иванов А. П.;Начальник;Цех 1;1001;8-912-100-10-01;Сидоров В. Н.;1\n"
        "Сидоров В. Н.;Мастер;Цех 1;;;;1\n"
        "Плохой;;;9999;;;1\n"
    )
    r = admin.post("/api/directory-import", json={"csv": text}).json()
    assert r["created"] == ["Иванов А. П.", "Сидоров В. Н."] and len(r["errors"]) == 1
    rows = {x["full_name"]: x for x in admin.get("/api/directory").json()}
    assert rows["Иванов А. П."]["substitute"] == "Сидоров В. Н."
    out = admin.get("/api/directory-export.csv")
    assert "Иванов А. П.;Начальник;Цех 1;1001" in out.text


def test_permissions(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    assert login(client, "op", PASSWORD).status_code == 200
    for url in ("/api/devices", "/api/phone-models", "/api/directory"):
        assert client.get(url).status_code == 403, url


def test_yealink_example_has_phonebook_and_base_url(admin):
    ex = admin.get("/api/phone-models/examples").json()[0]
    prev = admin.post("/api/phone-models/preview", json=ex).json()["text"]
    assert "remote_phonebook.data.1.url = http://pbx.example:8080/prov/directory.xml" in prev
    assert (
        admin.put("/api/settings/provisioning.base_url", json={"value": "ftp://x"}).status_code
        == 422
    )
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8080")
    set_setting(admin, "provisioning.sip_server", "pbx.local")
    m = admin.post("/api/phone-models", json=ex).json()
    e = mk_ext(admin)
    d = admin.post(
        "/api/devices", json={"mac": "001565aa0009", "model_id": m["id"], "extension_id": e["id"]}
    ).json()
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    assert "remote_phonebook.data.1.url = http://10.0.0.5:8080/prov/directory.xml" in text


def _keys_device(admin, mac="001565bb0001"):
    m = mk_model(admin, name="Тест K4", key_count=4)
    return admin.post("/api/devices", json={"mac": mac, "model_id": m["id"]}).json()


def test_keys_save_zones_and_limits(admin):
    d = _keys_device(admin)
    url = f"/api/devices/{d['id']}/keys"
    ok = admin.put(
        url,
        json={
            "modules": 1,
            "keys": [{"position": 1, "number": "7001"}, {"position": 44, "number": "7002"}],
        },
    )
    assert ok.status_code == 200 and ok.json()["modules"] == 1
    assert [k["position"] for k in ok.json()["keys"]] == [1, 44]
    over = admin.put(url, json={"modules": 0, "keys": [{"position": 5, "number": "7001"}]})
    assert over.status_code == 422
    dup = admin.put(
        url,
        json={
            "modules": 0,
            "keys": [{"position": 1, "number": "1"}, {"position": 1, "number": "2"}],
        },
    )
    assert dup.status_code == 422
    assert admin.put(url, json={"modules": 9, "keys": []}).status_code == 422
    assert admin.put("/api/devices/9999/keys", json={"keys": []}).status_code == 404


def test_keys_export_import_roundtrip(admin):
    d = _keys_device(admin, "001565bb0002")
    base = f"/api/devices/{d['id']}/keys"
    admin.put(
        base,
        json={
            "modules": 1,
            "keys": [
                {"position": 2, "number": "7001", "label": "=Хитрая"},
                {"position": 6, "number": "*97", "mode": "line"},
            ],
        },
    )
    r = admin.get(base + ".csv")
    assert r.status_code == 200 and r.text.startswith("﻿position;zone;mode;number;label")
    assert "2;phone;blf;7001;'=Хитрая" in r.text and "6;ext1;line;*97;" in r.text
    back = admin.post(base + "/parse", json={"csv": r.text}).json()
    assert back["errors"] == [] and back["modules_needed"] == 1
    assert back["keys"][0]["label"] == "=Хитрая" and back["keys"][1]["mode"] == "line"


def test_keys_parse_reports_bad_rows_without_writing(admin):
    d = _keys_device(admin, "001565bb0003")
    text = "position;number;label;mode\n1;7001;Шеф;BLF\nabc;7002;;\n1;7003;;\n2;70x;;\n3;7004;Линия;Линия\n999;7005;;\n"
    out = admin.post(f"/api/devices/{d['id']}/keys/parse", json={"csv": text}).json()
    assert [k["position"] for k in out["keys"]] == [1, 3]
    assert out["keys"][1]["mode"] == "line"
    assert sorted(e["line"] for e in out["errors"]) == [3, 4, 5, 7]
    assert admin.get("/api/devices").json()[0]["keys"] == []
    assert (
        admin.post(
            f"/api/devices/{d['id']}/keys/parse", json={"csv": "position;zzz\n1;2"}
        ).status_code
        == 422
    )


def test_keys_need_devices_permission(admin, client):
    d = _keys_device(admin, "001565bb0004")
    make_user(client.engine, "viewer1", role="auditor")
    c = TestClient(portal_app, client=("10.0.0.9", 1))
    login(c, "viewer1")
    assert c.get(f"/api/devices/{d['id']}/keys.csv").status_code in (401, 403)
    assert c.put(f"/api/devices/{d['id']}/keys", json={"keys": []}).status_code in (401, 403)


def test_config_server_falls_back_to_phone_request_host(admin, phone_net):
    m = mk_model(
        admin, name="Тест H1", template_body="cs={{ config_server }}|fw={{ firmware_server }}"
    )
    e = mk_ext(admin)
    d = admin.post(
        "/api/devices", json={"mac": "001565cc0001", "model_id": m["id"], "extension_id": e["id"]}
    ).json()
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    set_setting(admin, "provisioning.base_url", "")
    r = phone_net.get("/prov/001565cc0001.cfg", headers={"host": "192.168.2.150:8000"})
    assert r.status_code == 200, r.text
    assert "cs=192.168.2.150:8000/prov|" in r.text
    set_setting(admin, "provisioning.base_url", "http://10.9.9.9:8080")
    r = phone_net.get("/prov/001565cc0001.cfg", headers={"host": "192.168.2.150:8000"})
    assert "cs=10.9.9.9:8080/prov|" in r.text
    bad = admin.put(
        "/api/settings", json={"values": {"provisioning.base_url": "http://localhost:8000"}}
    )
    assert bad.status_code == 422
    assert d["id"]


def test_yealink_example_has_line_keys_and_expansion_module(admin, phone_net):
    ex = next(e for e in admin.get("/api/phone-models/examples").json() if e["vendor"] == "Yealink")
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8080")
    m = mk_model(
        admin,
        name="Yealink T46",
        key_count=3,
        template_body=ex["template_body"],
        file_name_pattern=ex["file_name_pattern"],
        content_type=ex["content_type"],
    )
    e1 = mk_ext(admin, "1001")
    d = admin.post(
        "/api/devices",
        json={
            "mac": "805ec0000001", "model_id": m["id"], "extension_id": e1["id"], "modules": 1,
            "keys": [
                {"position": 1, "number": "1002", "label": "Шеф"},
                {"position": 2, "number": "1", "mode": "line"},
                {"position": 4, "number": "1003"},
                {"position": 8, "number": "1004", "label": "Бухг"},
            ],
        },
    )  # fmt: skip
    assert d.status_code == 201, d.text
    text = phone_net.get("/prov/805ec0000001.cfg").text
    assert "linekey.1.type = 16" in text and "linekey.1.value = 1002" in text
    assert "linekey.2.type = 15" in text and "linekey.2.value" not in text
    assert "expansion_module.1.key.1.type = 16" in text
    assert "expansion_module.1.key.1.value = 1003" in text
    assert "expansion_module.1.key.5.label = Бухг" in text
    assert "static.auto_provision.server.url = http://10.0.0.5:8080/prov" in text


def test_key_label_cannot_inject_config_lines(admin, phone_net):
    m = mk_model(admin, name="Тест TXT", key_count=2, template_body=TEMPLATE)
    d = admin.post("/api/devices", json={"mac": "001565dd0001", "model_id": m["id"]}).json()
    bad = {
        "modules": 0,
        "keys": [{"position": 1, "number": "7001", "label": "Шеф\naccount.1.password=1"}],
    }
    assert admin.put(f"/api/devices/{d['id']}/keys", json=bad).status_code == 422
    long = {"modules": 0, "keys": [{"position": 1, "number": "7001", "label": "x" * 200}]}
    assert admin.put(f"/api/devices/{d['id']}/keys", json=long).status_code == 422
    from nodus import provisioning as pv

    out = pv.render(
        "a={{ v }}\nb={{ k[0].l }}", "text/plain", {"v": "x\r\ny=1", "k": [{"l": "p\nq"}]}
    )
    assert out == "a=x  y=1\nb=p q"
    xml = pv.render("a={{ v }}", "text/xml", {"v": "x\ny"})
    assert xml == "a=x\ny"


def test_fanvil_three_pages_roundtrip_and_clear(admin, monkeypatch):
    ex = next(
        e
        for e in admin.get("/api/phone-models/examples").json()
        if e["name"].startswith("Fanvil J6")
    )
    m = admin.post("/api/phone-models", json=ex)
    assert m.status_code == 201, m.text
    m = m.json()
    e = mk_ext(admin)
    set_setting(admin, "provisioning.sip_server", "pbx.local")
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8000")
    d = admin.post(
        "/api/devices", json={"mac": "001565bb0099", "model_id": m["id"], "extension_id": e["id"]}
    ).json()
    url = f"/api/devices/{d['id']}/keys"
    keys = [{"position": p, "number": "7000", "label": f"PAGE-{p}"} for p in (19, 39, 78)]
    r = admin.put(url, json={"modules": 1, "keys": keys})
    assert r.status_code == 200, r.text
    assert r.json()["key_layout"]["module_pages"] == 3
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    assert "--SIP Line List--  :" in text
    assert "Flash Protocol :4" in text and "http://10.0.0.5:8000/prov" in text
    for bank, i, pos in ((1, 1, 19), (2, 1, 39), (3, 20, 78)):
        section = text.split(f"--Extern Console{bank}--:")[1].split("--Extern Console")[0]
        assert f"exKey{i} Value :7000@1/bc**7000" in section
        assert f"exKey{i} Title :PAGE-{pos}" in section
    assert (
        admin.put(
            url, json={"modules": 1, "keys": [{"position": 79, "number": "7000"}]}
        ).status_code
        == 422
    )
    assert admin.put(url, json={"modules": 2, "keys": []}).status_code == 422
    csv = admin.get(f"/api/devices/{d['id']}/keys.csv").text
    parsed = admin.post(url + "/parse", json={"csv": csv}).json()
    assert parsed["modules_needed"] == 1 and not parsed["errors"]
    assert [k["position"] for k in parsed["keys"]] == [19, 39, 78]
    assert admin.put(url, json={"modules": 0, "keys": []}).status_code == 200
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    assert "7000@" not in text and "exKey20 Type :0" in text and "--Extern Console3--:" in text
    result = admin.post("/api/devices/command", json={"ids": [d["id"]], "command": "sync"}).json()
    assert not result["results"][0]["ok"] and "Fanvil" in result["results"][0]["error"]
    from nodus.routers import phones

    called = []

    def sync(numbers):
        called.extend(numbers)
        return [(n, None) for n in numbers]

    monkeypatch.setattr(phones, "_ami_check_sync", sync)
    confirmed = admin.post(
        "/api/devices/command", json={"ids": [d["id"]], "command": "sync", "confirm": True}
    ).json()
    assert confirmed["results"][0]["ok"] and called == [e["number"]]
    monkeypatch.setattr(phones.rs, "busy_numbers", lambda db: {e["number"]})
    busy = admin.post(
        "/api/devices/command", json={"ids": [d["id"]], "command": "sync", "confirm": True}
    ).json()
    assert not busy["results"][0]["ok"] and "разговор" in busy["results"][0]["error"]
    assert called == [e["number"]]

    # Department keys reach expansion pages; personal assignments take precedence.
    from sqlalchemy.orm import Session

    from nodus.models import Device

    t = admin.post(
        "/api/key-templates",
        json={"name": "Fanvil department", "items": [{"position": 78, "number": "7001"}]},
    ).json()
    with Session(admin.engine) as db:
        dev = db.get(Device, d["id"])
        dev.modules = 1
        dev.key_template_id = t["id"]
        db.commit()
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    assert "exKey20 Value :7001@1/bc**7001" in text
    assert (
        admin.put(
            url, json={"modules": 1, "keys": [{"position": 78, "number": "7002"}]}
        ).status_code
        == 200
    )
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    assert "exKey20 Value :7002@1/bc**7002" in text and "7001@" not in text
    from nodus import reboot_service

    with Session(admin.engine) as db:
        jobs, skipped = reboot_service.collect(db, [d["id"]], True)
    assert not jobs and skipped[0]["reason"] == "unsupported_vendor"
    from tests.test_config_export import do_import, export

    assert do_import(admin, export(admin), confirm=True).status_code == 200
    restored = next(
        m for m in admin.get("/api/phone-models").json() if m["name"].startswith("Fanvil J6")
    )
    assert restored["key_layout"]["module_pages"] == 3


def test_key_layout_validation(admin):
    for layout in (
        {"module_pages": 0},
        {"max_modules": 5},
        {"module_page_size": 0},
        {"unknown": 1},
    ):
        assert (
            admin.post(
                "/api/phone-models", json={"name": "Bad layout", "key_layout": layout}
            ).status_code
            == 422
        )


def test_model_delete_preserves_removed_devices_and_allows_name_reuse(admin):
    from sqlalchemy.orm import Session

    from nodus.models import Device, PhoneModel

    m = mk_model(admin)
    d = admin.post("/api/devices", json={"mac": "001565cc0099", "model_id": m["id"]}).json()
    url = f"/api/phone-models/{m['id']}"
    assert admin.delete(url).status_code == 409
    assert admin.delete(f"/api/devices/{d['id']}").status_code == 200
    assert admin.delete(url).status_code == 200
    assert all(x["id"] != m["id"] for x in admin.get("/api/phone-models").json())
    assert admin.put(url, json=m).status_code == 404
    assert (
        admin.post("/api/devices", json={"mac": "001565cc0098", "model_id": m["id"]}).status_code
        == 422
    )
    with Session(admin.engine) as db:
        assert db.get(Device, d["id"]).model_id == m["id"]
        assert db.get(PhoneModel, m["id"]).is_deleted
    assert mk_model(admin)["id"] != m["id"]


def test_fanvil_params_inherit_and_migration_preserves_custom(admin, monkeypatch):
    import importlib.util
    from pathlib import Path

    from sqlalchemy.orm import Session

    from nodus.models import PhoneModel
    from nodus.provisioning_fanvil import FANVIL_J6_EXAMPLE as ex

    m = admin.post("/api/phone-models", json=ex).json()
    e = mk_ext(admin)
    set_setting(admin, "provisioning.sip_server", "pbx.local")
    profile = admin.post(
        "/api/phone-workspace/profiles",
        json={
            "name": "Fanvil profile",
            "params": {
                "brightness": 50,
                "language": "en",
                "screensaver": True,
                "auto_answer": True,
                "date_format": 5,
                "time_format": 0,
            },
        },
    ).json()
    d = admin.post(
        "/api/devices",
        json={
            "mac": "001565bb0088",
            "model_id": m["id"],
            "extension_id": e["id"],
            "profile_id": profile["id"],
        },
    ).json()
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    for line in (
        "LCD Luminance Level:8",
        "Default Language :en",
        "Timeout To Screensaver :7200",
        "SIP1 Auto Answer :1",
        "Date Display Style :9",
        "Time Display Style :1",
    ):
        assert line in text
    assert (
        admin.put(
            f"/api/devices/{d['id']}",
            json={**d, "params": {"brightness": 0, "screensaver": False, "auto_answer": False}},
        ).status_code
        == 200
    )
    text = admin.get(f"/api/devices/{d['id']}/config").json()["text"]
    assert (
        "LCD Luminance Level:1" in text
        and "Timeout To Screensaver :0" in text
        and "SIP1 Auto Answer :0" in text
    )
    path = Path(__file__).resolve().parents[2] / "migrations/versions/0077_fanvil_params.py"
    spec = importlib.util.spec_from_file_location("fanvil_params_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    custom = mk_model(
        admin, name="Custom Fanvil", vendor="Fanvil", template_body="custom={{ number }}"
    )
    with Session(admin.engine) as db:
        stock = db.get(PhoneModel, m["id"])
        before = dict(stock.params)
        for old in migration.KNOWN_BODIES:
            stock.template_body = old
            db.flush()
            monkeypatch.setattr(migration.op, "get_bind", lambda: db.connection())
            migration.upgrade()
            db.expire(stock)
            assert stock.template_body == ex["template_body"]
            assert stock.params == before
        assert db.get(PhoneModel, custom["id"]).template_body == "custom={{ number }}"
        db.rollback()
