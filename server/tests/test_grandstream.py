# ruff: noqa: F811
import re

import sqlalchemy as sa

from nodus import provisioning as pv
from tests.test_phones import admin, mk_ext, phone_net, set_setting  # noqa: F401


def gs_model(c, idx, **kw):
    key = {1: "GXP1610", 2: "GXP2170", 3: "GRP2613"}[idx]
    ex = next(e for e in c.get("/api/phone-models/examples").json() if key in e["name"])
    body = {k: ex[k] for k in ("name", "vendor", "file_name_pattern", "content_type", "key_count")}
    body["template_body"] = ex["template_body"]
    body.update(kw)
    r = c.post("/api/phone-models", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_examples_render_and_timezones(admin):
    ex = admin.get("/api/phone-models/examples").json()
    names = [e["name"] for e in ex]
    assert any("GXP1610" in n for n in names) and any("GRP26" in n for n in names)
    for e in ex:
        r = admin.post("/api/phone-models/preview", json={
            **{k: e[k] for k in ("name", "file_name_pattern", "content_type", "template_body")},
            "key_count": e["key_count"],
        })  # fmt: skip
        assert r.status_code == 200, r.text
    zones = admin.get("/api/phone-timezones").json()
    assert zones[0]["value"] == "auto"
    assert any(z["value"] == "Asia/Yekaterinburg" for z in zones)
    ids = {z["value"] for z in zones}
    for city in ("Europe/Kaliningrad", "Europe/Moscow", "Europe/Samara", "Asia/Omsk",
                 "Asia/Krasnoyarsk", "Asia/Irkutsk", "Asia/Yakutsk", "Asia/Vladivostok",
                 "Asia/Magadan", "Asia/Kamchatka"):  # fmt: skip
        assert city in ids, city


def test_params_validation_and_secret(admin):
    m = gs_model(admin, 1)
    assert (
        m["params"]["timezone"] == "Asia/Yekaterinburg"
        and m["params"]["has_admin_password"] is False
    )
    base = {
        k: m[k] for k in ("name", "template_body", "file_name_pattern", "content_type", "key_count")
    }

    def put(params):
        return admin.put(f"/api/phone-models/{m['id']}", json={**base, "params": params})

    assert put({"timezone": "Mars/Base"}).status_code == 422
    assert put({"vlan_tag": 5000}).status_code == 422
    assert put({"nope": 1}).status_code == 422
    assert put({"admin_password": "ab"}).status_code == 422
    ok = put({"timezone": "Europe/Moscow", "admin_password": "Sup3rSecret"})
    assert ok.status_code == 200 and ok.json()["params"]["has_admin_password"] is True
    assert "Sup3rSecret" not in ok.text
    with admin.engine.connect() as c:
        raw = c.scalar(sa.text("select params::text from phone_models where id=:i"), {"i": m["id"]})
    assert "Sup3rSecret" not in raw and "admin_password_enc" in raw
    # пустой пароль — оставить прежний
    again = put({"timezone": "Asia/Omsk", "admin_password": ""})
    assert again.json()["params"]["has_admin_password"] is True


def test_gxp2170_config_keys_template_and_second_line(admin, phone_net):
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8080")
    set_setting(admin, "provisioning.ntp_server", "10.0.0.2")
    m = gs_model(admin, 2)
    admin.put(f"/api/phone-models/{m['id']}", json={
        "name": m["name"], "template_body": m["template_body"], "key_count": 16,
        "file_name_pattern": "cfg{mac}.xml", "content_type": "text/xml; charset=utf-8",
        "params": {"timezone": "Asia/Yekaterinburg", "admin_password": "Adm1nPass"},
    })  # fmt: skip
    e1, e2 = mk_ext(admin, "1001", "Иванов & Ко"), mk_ext(admin, "1002", "Петров")
    tpl = admin.post("/api/key-templates", json={"name": "Бухгалтерия", "items": [
        {"position": 1, "number": "1010", "label": "Главбух"},
        {"position": 2, "number": "1011", "label": "Касса", "mode": "line"},
    ]})  # fmt: skip
    assert tpl.status_code == 201, tpl.text
    assert admin.post("/api/key-templates", json={"name": "Бухгалтерия"}).status_code == 409
    d = admin.post("/api/devices", json={
        "mac": "c074ad1a0c40", "model_id": m["id"], "extension_id": e1["id"],
        "extension2_id": e2["id"], "key_template_id": tpl.json()["id"],
        "keys": [{"position": 2, "number": "1099", "label": "Личная"}],
    })  # fmt: skip
    assert d.status_code == 201, d.text
    assert d.json()["number2"] == "1002" and d.json()["key_template"] == "Бухгалтерия"
    r = phone_net.get("/prov/cfgc074ad1a0c40.xml")
    assert r.status_code == 200
    x = r.text
    assert "<P35>1001</P35>" in x and f"<P34>{e1['sip_password']}</P34>" in x
    assert "<P404>1002</P404>" in x and f"<P406>{e2['sip_password']}</P406>" in x
    assert "<P47>10.0.0.5:5060</P47>" in x and "<P64>YEKT-5</P64>" in x
    assert "<P2>Adm1nPass</P2>" in x and "<P30>10.0.0.2</P30>" in x
    assert "<P237>10.0.0.5:8080/prov</P237>" in x
    assert "Иванов &amp; Ко" in x
    # линии занимают первые ячейки (режим 0), клавиши портала идут за ними
    assert "<P1363>0</P1363>" in x and re.search(r"<P1365>0</P1365>\s*<P1366>1</P1366>", x)
    # кнопка 1 из шаблона отдела, кнопка 2 — личная поверх шаблона
    assert re.search(
        r"<P1367>11</P1367>\s*<P1368>0</P1368>\s*<P1469>Главбух</P1469>\s*<P1470>1010", x
    )
    assert re.search(
        r"<P1369>11</P1369>\s*<P1370>0</P1370>\s*<P1471>Личная</P1471>\s*<P1472>1099", x
    )
    # правка шаблона отдела видна всем устройствам сразу
    admin.put(f"/api/key-templates/{tpl.json()['id']}", json={"name": "Бухгалтерия", "items": [
        {"position": 1, "number": "1020", "label": "Новый"}]})  # fmt: skip
    assert "<P1470>1020</P1470>" in phone_net.get("/prov/cfgc074ad1a0c40.xml").text
    # вторая линия без первой нельзя
    bad = admin.post("/api/devices", json={"mac": "c074ad1a0c41", "model_id": m["id"],
                                           "extension2_id": e2["id"]})  # fmt: skip
    assert bad.status_code == 422
    # шаблон, который используют, удалить можно: у устройств он просто пропадёт
    assert admin.delete(f"/api/key-templates/{tpl.json()['id']}").status_code == 200
    after = phone_net.get("/prov/cfgc074ad1a0c40.xml").text
    assert "<P1470>" not in after and "<P1472>1099</P1472>" in after  # слот по номеру кнопки


def test_gxp1610_two_keys_only(admin, phone_net):
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    m = gs_model(admin, 1)
    e = mk_ext(admin)
    admin.post("/api/devices", json={"mac": "c074ad000001", "model_id": m["id"],
        "extension_id": e["id"], "keys": [
            {"position": 1, "number": "1", "label": "a"}, {"position": 2, "number": "2"}]})  # fmt: skip
    x = phone_net.get("/prov/cfgc074ad000001.xml").text
    assert "<P1466>1</P1466>" in x and "<P1468>2</P1468>" in x
    assert "<P2>" not in x  # пароль администратора не задан — поле не трогаем
    assert "<P401>0</P401>" in x


def test_phonebook_and_firmware(admin, phone_net, tmp_path):
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8080")
    set_setting(admin, "provisioning.firmware_dir", str(tmp_path / "fw"))
    e = mk_ext(admin)
    admin.post("/api/directory", json={"full_name": "Иванов", "number": "1001"})
    assert "<phonenumber>1001</phonenumber>" in phone_net.get("/prov/phonebook.xml").text
    m = gs_model(admin, 3)
    up = admin.put(f"/api/phone-models/{m['id']}/firmware?name=grp2615fw.bin", content=b"BIN" * 10)
    assert up.status_code == 200 and up.json()["firmware_file"] == "grp2615fw.bin"
    assert (
        admin.put(f"/api/phone-models/{m['id']}/firmware?name=../x", content=b"1").status_code
        == 422
    )
    assert (
        admin.put(f"/api/phone-models/{m['id']}/firmware?name=a.bin", content=b"").status_code
        == 422
    )
    assert not [p for p in (tmp_path / "fw").iterdir() if p.name.startswith(".upload")]
    got = phone_net.get("/prov/firmware/grp2615fw.bin")
    assert got.status_code == 200 and got.content == b"BIN" * 10
    assert phone_net.get("/prov/firmware/other.bin").status_code == 404
    admin.post("/api/devices", json={"mac": "c074ad000002", "model_id": m["id"],
                                     "extension_id": e["id"]})  # fmt: skip
    x = phone_net.get("/prov/cfgc074ad000002.xml").text
    assert "<P192>10.0.0.5:8080/prov/firmware/grp2615fw.bin</P192>" in x
    set_setting(admin, "provisioning.firmware_enabled", False)
    assert phone_net.get("/prov/firmware/grp2615fw.bin").status_code == 404
    assert "<P192>" not in phone_net.get("/prov/cfgc074ad000002.xml").text
    set_setting(admin, "provisioning.firmware_enabled", True)
    assert admin.delete(f"/api/phone-models/{m['id']}/firmware").json()["firmware_file"] is None
    assert not (tmp_path / "fw" / "grp2615fw.bin").exists()


def test_reboot_skips_and_runs(admin, monkeypatch):
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    m = gs_model(admin, 2)
    e1, e2 = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б")
    ids = []
    for i, e in enumerate((e1, e2), start=1):
        ids.append(admin.post("/api/devices", json={"mac": f"c074ad00010{i}", "model_id": m["id"],
                                                    "extension_id": e["id"]}).json()["id"])  # fmt: skip
    # без пароля администратора и без адреса — пропуск
    r = admin.post("/api/devices/reboot", json={"ids": ids}).json()
    assert r["queued"] == 0 and {s["reason"] for s in r["skipped"]} == {"no_ip"}
    admin.put(f"/api/phone-models/{m['id']}", json={
        "name": m["name"], "template_body": m["template_body"], "key_count": 16,
        "file_name_pattern": "cfg{mac}.xml", "content_type": "text/xml; charset=utf-8",
        "params": {"admin_password": "Adm1nPass"}})  # fmt: skip
    with admin.engine.begin() as c:
        c.execute(sa.text("update devices set last_ip='10.1.1.1' where id=:i"), {"i": ids[0]})
        c.execute(sa.text("update devices set last_ip='10.1.1.2' where id=:i"), {"i": ids[1]})
    sent, naps = [], []
    monkeypatch.setattr(pv, "spawn", lambda f: f())
    monkeypatch.setattr(pv, "pause", naps.append)
    monkeypatch.setattr(pv, "reboot_device", lambda ip, pw: (sent.append((ip, pw)) or True, None))
    # 1002 разговаривает — пропускаем
    from sqlalchemy.orm import Session

    from nodus import cdr_service

    with Session(admin.engine) as db:
        cdr_service.start_call(
            db, uniqueid="u1", direction="internal", caller="1002", callee="1005"
        )
        db.commit()
    r = admin.post("/api/devices/reboot", json={"ids": ids}).json()
    assert r["queued"] == 1 and r["skipped"][0]["reason"] == "busy"
    assert sent == [("10.1.1.1", "Adm1nPass")] and naps == []
    sent.clear()
    set_setting(admin, "provisioning.reboot_batch_size", 1)
    r = admin.post("/api/devices/reboot", json={"ids": ids, "force": True}).json()
    assert r["queued"] == 2 and len(sent) == 2 and naps == [10] and r["seconds"] == 10
    assert admin.post("/api/devices/reboot", json={"ids": []}).status_code == 422
    with admin.engine.connect() as c:
        assert (
            c.scalar(sa.text("select count(*) from audit_log where action='devices_reboot_done'"))
            == 2
        )
        details = c.scalar(
            sa.text(
                "select details::text from audit_log where action='devices_reboot_started' limit 1"
            )
        )
    assert "Adm1nPass" not in details


def test_import_csv(admin):
    m = gs_model(admin, 2)
    gs_model(admin, 1)
    mk_ext(admin, "1001", "А")
    text = (
        "MAC;Номер;Модель\n"
        "C0:74:AD:00:00:01;1001;Grandstream GXP2170\n"
        "c074ad000002;9999;Grandstream GXP1610 / GXP1620\n"
        "c074ad000003;1001;Нет такой\n"
        "zz;1001;Grandstream GXP2170\n"
        "c074ad000001;1001;Grandstream GXP2170\n"
    )
    dry = admin.post("/api/devices/import", json={"text": text}).json()
    assert dry["dry_run"] and dry["created"] == 2 and dry["errors"] == 3
    assert dry["rows"][1]["status"] == "warning"
    assert admin.get("/api/devices").json() == []  # пробный прогон ничего не пишет
    real = admin.post("/api/devices/import", json={"text": text, "dry_run": False}).json()
    assert real["created"] == 2
    devs = admin.get("/api/devices").json()
    assert {d["mac"] for d in devs} == {"C0:74:AD:00:00:01", "C0:74:AD:00:00:02"}
    # повторный запуск обновляет, а не дублирует
    again = admin.post("/api/devices/import", json={"text": "mac,number\nc074ad000002,1001\n",
                                                    "model_id": m["id"], "dry_run": False}).json()  # fmt: skip
    assert again["updated"] == 1
    assert len(admin.get("/api/devices").json()) == 2
    assert admin.post("/api/devices/import", json={"text": "номер\n1001\n"}).status_code == 422


def test_posix_timezone():
    assert pv.posix_timezone("Asia/Yekaterinburg") == "YEKT-5"
    assert pv.posix_timezone("auto") == "auto"
    assert pv.posix_timezone("garbage") == "auto"


def test_utc_offset_and_other_vendors(admin):
    assert pv.utc_offset("Asia/Yekaterinburg") == "+5"
    assert pv.utc_offset("Europe/Moscow") == "+3"
    assert pv.utc_offset("auto") == ""
    names = [e["name"] for e in admin.get("/api/phone-models/examples").json()]
    assert "Fanvil (пример шаблона)" in names
    for e in admin.get("/api/phone-models/examples").json():
        if e["vendor"] in ("Fanvil", "Yealink"):
            r = admin.post(
                "/api/phone-models/preview",
                json={
                    k: e[k]
                    for k in (
                        "name",
                        "file_name_pattern",
                        "content_type",
                        "template_body",
                        "key_count",
                    )
                },
            )
            assert r.status_code == 200, r.text
            if e["vendor"] == "Yealink":
                assert "local_time.time_zone = +5" in r.json()["text"]


def test_device_modules_extend_key_limit(admin):
    m = gs_model(admin, 2)  # у модели key_count = 16
    base = {"mac": "c074ad0000aa", "model_id": m["id"]}
    r = admin.post("/api/devices", json={**base, "keys": [{"position": 17, "number": "1001"}]})
    assert r.status_code == 422  # без модуля клавиши 17 нет
    r = admin.post(
        "/api/devices",
        json={
            **base,
            "modules": 1,
            "keys": [{"position": 17, "number": "1001"}, {"position": 56, "number": "1002"}],
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["modules"] == 1
    r = admin.post(
        "/api/devices",
        json={
            **base,
            "mac": "c074ad0000ab",
            "modules": 1,
            "keys": [{"position": 57, "number": "1001"}],
        },
    )
    assert r.status_code == 422  # 16 + 40 = 56
    assert (
        admin.post("/api/devices", json={**base, "mac": "c074ad0000ac", "modules": 5}).status_code
        == 422
    )
    did = admin.get("/api/devices").json()[0]["id"]
    keys = [{"position": 17, "number": "1001"}]
    r = admin.put(f"/api/devices/{did}", json={**base, "modules": 0, "keys": keys})
    assert r.status_code == 422  # убрали модуль, а клавиши за пределом остались


def test_timezone_list_is_valid():
    """Единый список поясов: зоны существуют, строки для телефонов согласованы со смещением."""
    import json
    from pathlib import Path
    from zoneinfo import ZoneInfo

    from nodus import provisioning

    rows = json.loads(Path(provisioning.__file__).with_name("timezones.json").read_text("utf-8"))
    assert sum(r["group"] == "ru" for r in rows) >= 25
    assert len({r["id"] for r in rows}) == len(rows)
    for r in rows:
        ZoneInfo(r["id"])  # зона IANA существует
        assert r["posix"].endswith(str(-r["offset"]) if r["offset"] else "0"), r


def test_gxp2170_virtual_keys_use_other_mode_and_p_groups(admin, phone_net):
    """Ячейки 13+ — виртуальные клавиши: режим BLF = 1, группы по четыре от P23800."""
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8080")
    m = gs_model(admin, 2)
    admin.put(f"/api/phone-models/{m['id']}", json={
        "name": m["name"], "template_body": m["template_body"], "key_count": 16,
        "file_name_pattern": "cfg{mac}.xml", "content_type": "text/xml; charset=utf-8",
    })  # fmt: skip
    e1 = mk_ext(admin, "1001")
    keys = [{"position": 11, "number": "1111", "label": "Физ"},
            {"position": 12, "number": "1212", "label": "Вирт"}]  # fmt: skip
    assert (
        admin.post(
            "/api/devices",
            json={
                "mac": "c074ad1a0c50",
                "model_id": m["id"],
                "extension_id": e1["id"],
                "keys": keys,
            },
        ).status_code
        == 201
    )
    x = phone_net.get("/prov/cfgc074ad1a0c50.xml").text
    # одна линия: позиция 11 → ячейка 12 (P23820, режим 11), позиция 12 → ячейка 13 (P23824, режим 1)
    assert re.search(
        r"<P23820>11</P23820>\s*<P23821>0</P23821>\s*<P23822>Физ</P23822>\s*<P23823>1111", x
    )
    assert re.search(
        r"<P23824>1</P23824>\s*<P23825>0</P23825>\s*<P23826>Вирт</P23826>\s*<P23827>1212", x
    )


def test_grp_keys_use_same_cells_with_own_mode_codes(admin, phone_net):
    """GRP26xx: те же ячейки, что у GXP2170, но линия = 31 (по экспорту аппарата)."""
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    set_setting(admin, "provisioning.base_url", "http://10.0.0.5:8080")
    m = gs_model(admin, 3)
    e1 = mk_ext(admin, "1001")
    d = admin.post(
        "/api/devices",
        json={
            "mac": "c074ad1a0c60",
            "model_id": m["id"],
            "extension_id": e1["id"],
            "keys": [{"position": 1, "number": "1010", "label": "А"}],
        },
    )
    assert d.status_code == 201, d.text
    x = phone_net.get("/prov/cfgc074ad1a0c60.xml").text
    assert "<P1363>31</P1363>" in x and "<P1364>0</P1364>" in x
    assert re.search(r"<P1365>1</P1365>\s*<P1366>0</P1366>\s*<P1467>А</P1467>\s*<P1468>1010", x)


def _cmd_setup(admin, with_password=True):
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    m = gs_model(admin, 2)
    e1 = mk_ext(admin, "1001", "А")
    d = admin.post(
        "/api/devices",
        json={"mac": "c074ad000201", "model_id": m["id"], "extension_id": e1["id"]},
    ).json()
    if with_password:
        admin.put(
            f"/api/phone-models/{m['id']}",
            json={
                "name": m["name"], "template_body": m["template_body"], "key_count": 16,
                "file_name_pattern": "cfg{mac}.xml", "content_type": "text/xml; charset=utf-8",
                "params": {"admin_password": "Adm1nPass"},
            },
        )  # fmt: skip
    with admin.engine.begin() as c:
        c.execute(sa.text("update devices set last_ip='10.1.1.1' where id=:i"), {"i": d["id"]})
    return d["id"]


def test_device_commands_call_phone_api(admin, monkeypatch):
    did = _cmd_setup(admin)
    sent = []

    def fake(ip, pw, endpoint, params=None, timeout=5.0):
        sent.append((ip, pw, endpoint, params))
        return True, None, "ok-body"

    monkeypatch.setattr(pv, "phone_api", fake)
    r = admin.post("/api/devices/command", json={"ids": [did], "command": "endcall"}).json()
    assert r["results"][0]["ok"] and r["results"][0]["text"] == "ok-body"
    admin.post("/api/devices/command", json={"ids": [did], "command": "dnd"})
    admin.post("/api/devices/command", json={"ids": [did], "command": "dial", "number": "*97"})
    admin.post("/api/devices/command", json={"ids": [did], "command": "status"})
    assert [(s[2], s[3]) for s in sent] == [
        ("api-phone_operation", {"cmd": "endcall"}),
        ("api-send_key", {"keys": "DND"}),
        ("api-make_call", {"phonenumber": "*97"}),
        ("api-get_line_status", {}),
    ]
    assert sent[0][:2] == ("10.1.1.1", "Adm1nPass")
    with admin.engine.connect() as c:
        n = c.scalar(sa.text("select count(*) from audit_log where action='devices_command'"))
        assert n == 4


def test_device_commands_rules(admin, monkeypatch):
    did = _cmd_setup(admin, with_password=False)
    monkeypatch.setattr(pv, "phone_api", lambda *a, **k: (True, None, ""))
    url = "/api/devices/command"
    no_pw = admin.post(url, json={"ids": [did], "command": "endcall"}).json()["results"][0]
    assert not no_pw["ok"] and "пароль" in no_pw["error"]
    assert admin.post(url, json={"ids": [did], "command": "format"}).status_code == 422
    assert admin.post(url, json={"ids": [did], "command": "dial"}).status_code == 422
    bad = {"ids": [did], "command": "dial", "number": "7001;rm"}
    assert admin.post(url, json=bad).status_code == 422
    assert admin.post(url, json={"ids": [did], "command": "reset"}).status_code == 422
    assert admin.post(url, json={"ids": [], "command": "status"}).status_code == 422
    big = {"ids": list(range(1, 40)), "command": "status"}
    assert admin.post(url, json=big).status_code == 422


def test_device_sync_uses_ami_notify(admin, monkeypatch):
    from nodus.routers import phones

    did = _cmd_setup(admin, with_password=False)
    got = []
    monkeypatch.setattr(
        phones, "_ami_check_sync", lambda nums: got.append(nums) or [(n, None) for n in nums]
    )
    r = admin.post("/api/devices/command", json={"ids": [did], "command": "sync"}).json()
    assert got == [["1001"]] and r["results"][0]["ok"]

    def boom(nums):
        raise RuntimeError("AMI недоступен")

    monkeypatch.setattr(phones, "_ami_check_sync", boom)
    r = admin.post("/api/devices/command", json={"ids": [did], "command": "sync"}).json()
    assert not r["results"][0]["ok"] and "Asterisk" in r["results"][0]["error"]


def _two_phones(admin, monkeypatch, n=7):
    """n аппаратов с адресом и паролем; отправка и паузы записываются."""
    set_setting(admin, "provisioning.sip_server", "10.0.0.5")
    m = gs_model(admin, 2)
    admin.put(f"/api/phone-models/{m['id']}", json={
        "name": m["name"], "template_body": m["template_body"], "key_count": 16,
        "file_name_pattern": "cfg{mac}.xml", "content_type": "text/xml; charset=utf-8",
        "params": {"admin_password": "Adm1nPass"}})  # fmt: skip
    ids = []
    for i in range(n):
        e = mk_ext(admin, f"10{i:02d}", f"Т{i}")
        d = admin.post("/api/devices", json={"mac": f"c074ad0002{i:02d}", "model_id": m["id"],
                                             "extension_id": e["id"]}).json()  # fmt: skip
        ids.append(d["id"])
        with admin.engine.begin() as c:
            c.execute(sa.text("update devices set last_ip=:ip where id=:i"),
                      {"ip": f"10.2.0.{i + 1}", "i": d["id"]})  # fmt: skip
    log: list[tuple[str, str]] = []
    monkeypatch.setattr(pv, "spawn", lambda f: f())
    monkeypatch.setattr(pv, "pause", lambda s: log.append(("pause", s)))
    monkeypatch.setattr(pv, "reboot_device", lambda ip, pw: (log.append(("reboot", ip)) or True, None))
    return ids, log


def test_reboot_all_goes_in_batches(admin, monkeypatch):
    ids, log = _two_phones(admin, monkeypatch, 7)
    set_setting(admin, "provisioning.reboot_batch_size", 3)
    set_setting(admin, "provisioning.reboot_pause_seconds", 20)
    r = admin.post("/api/devices/reboot", json={"all": True}).json()
    assert r["queued"] == 7 and r["batch"] == 3 and r["pause"] == 20 and r["seconds"] == 40
    kinds = [k for k, _ in log]
    assert kinds == ["reboot"] * 3 + ["pause"] + ["reboot"] * 3 + ["pause"] + ["reboot"]
    assert admin.post("/api/devices/reboot", json={}).status_code == 422


def test_reboot_needs_edit_permission(admin, client, monkeypatch):
    from fastapi.testclient import TestClient

    from nodus.main import app
    from tests.helpers import login, make_user

    _two_phones(admin, monkeypatch, 1)
    make_user(client.engine, "viewer_rb", role="auditor")
    viewer = TestClient(app, client=("10.0.0.9", 1))
    login(viewer, "viewer_rb")
    assert viewer.post("/api/devices/reboot", json={"all": True}).status_code in (401, 403)
    assert viewer.get("/api/phone-reboot-schedule").status_code in (401, 403)
    assert viewer.put("/api/phone-reboot-schedule", json={}).status_code in (401, 403)


def test_reboot_schedule_api_validates_and_audits(admin):
    body = {"enabled": True, "days": ["пт", "пн"], "time": "03:30", "batch_size": 4,
            "pause_seconds": 30}  # fmt: skip
    r = admin.put("/api/phone-reboot-schedule", json=body).json()
    assert r["days"] == ["пн", "пт"] and r["time"] == "03:30" and r["last_run"] is None
    assert admin.get("/api/phone-reboot-schedule").json() == r
    for bad in (
        {"days": []}, {"days": ["xx"]}, {"time": "25:00"}, {"time": "3:30"},
        {"batch_size": 0}, {"batch_size": 51}, {"pause_seconds": 0}, {"pause_seconds": 301},
    ):  # fmt: skip
        assert admin.put("/api/phone-reboot-schedule", json={**body, **bad}).status_code == 422
    with admin.engine.connect() as c:
        assert c.scalar(sa.text(
            "select count(*) from audit_log where action='devices_reboot_schedule'")) == 1  # fmt: skip


def test_scheduled_reboot_by_day_time_and_once_a_day(admin, monkeypatch, fake_clock):
    from nodus import reboot_service as rs

    ids, log = _two_phones(admin, monkeypatch, 4)
    set_setting(admin, "station.timezone", "UTC")
    day = rs.WEEKDAYS[fake_clock.now.weekday()]
    other = rs.WEEKDAYS[(fake_clock.now.weekday() + 1) % 7]
    sched = {"enabled": True, "days": [day], "time": "03:00", "batch_size": 2, "pause_seconds": 5}
    admin.put("/api/phone-reboot-schedule", json=sched)
    # до назначенного времени
    fake_clock.now = fake_clock.now.replace(hour=2, minute=59)
    assert rs.tick(admin.engine) is None and log == []
    # день не тот
    admin.put("/api/phone-reboot-schedule", json={**sched, "days": [other]})
    fake_clock.now = fake_clock.now.replace(hour=3, minute=1)
    assert rs.tick(admin.engine) is None and log == []
    # слишком поздно (станция была выключена)
    admin.put("/api/phone-reboot-schedule", json=sched)
    fake_clock.now = fake_clock.now.replace(hour=5, minute=30)
    assert rs.tick(admin.engine) is None and log == []
    # в срок
    fake_clock.now = fake_clock.now.replace(hour=3, minute=1)
    out = rs.tick(admin.engine)
    assert out["ok"] == 4 and [k for k, _ in log] == ["reboot"] * 2 + ["pause"] + ["reboot"] * 2
    # повторно в тот же день — нет
    log.clear()
    assert rs.tick(admin.engine) is None and log == []
    assert admin.get("/api/phone-reboot-schedule").json()["last_run"] is not None
    # выключено — нет, даже в новый день
    admin.put("/api/phone-reboot-schedule", json={**sched, "enabled": False})
    fake_clock.now = fake_clock.now + __import__("datetime").timedelta(days=7)
    assert rs.tick(admin.engine) is None and log == []
    with admin.engine.connect() as c:
        assert c.scalar(sa.text(
            "select count(*) from audit_log where action='devices_reboot_scheduled'")) == 1  # fmt: skip


def test_scheduled_reboot_skips_busy_phone(admin, monkeypatch, fake_clock):
    from sqlalchemy.orm import Session

    from nodus import cdr_service
    from nodus import reboot_service as rs

    ids, log = _two_phones(admin, monkeypatch, 3)
    set_setting(admin, "station.timezone", "UTC")
    fake_clock.now = fake_clock.now.replace(hour=3, minute=1)
    day = rs.WEEKDAYS[fake_clock.now.weekday()]
    admin.put("/api/phone-reboot-schedule", json={"enabled": True, "days": [day], "time": "03:00",
                                                  "batch_size": 5, "pause_seconds": 5})  # fmt: skip
    with Session(admin.engine) as db:
        cdr_service.start_call(db, uniqueid="u9", direction="internal", caller="1001", callee="1999")
        db.commit()
    out = rs.tick(admin.engine)
    assert out["ok"] == 2 and ("reboot", "10.2.0.2") not in log


def test_second_reboot_is_refused_while_first_runs(admin, monkeypatch):
    from nodus import reboot_service as rs

    _two_phones(admin, monkeypatch, 2)
    monkeypatch.setattr(pv, "spawn", lambda f: None)  # поток «ещё не закончил»
    try:
        assert admin.post("/api/devices/reboot", json={"all": True}).json()["queued"] == 2
        assert rs.is_running()
        r = admin.post("/api/devices/reboot", json={"all": True})
        assert r.status_code == 409
        assert rs.tick(admin.engine) is None  # расписание тоже ждёт
    finally:
        rs._active.clear()


def test_templates_enable_click_to_dial_and_dnd_key(admin):
    for e in admin.get("/api/phone-models/examples").json():
        if e["vendor"] == "Grandstream":
            assert "<P1561>1</P1561>" in e["template_body"], e["name"]
            assert "<P1565>0</P1565>" in e["template_body"], e["name"]
