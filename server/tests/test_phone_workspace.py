# ruff: noqa: F811
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import clock
from nodus import provisioning as pv
from nodus.models import Device, Extension, PhoneModel, PsContact
from tests.helpers import login, make_user
from tests.test_phones import admin, mk_ext, mk_model, set_setting  # noqa: F401


def device(c, model, ext=None, mac="001565aa0001", **kw):
    r = c.post(
        "/api/devices",
        json={
            "mac": mac,
            "model_id": model["id"],
            "extension_id": ext["id"] if ext else None,
            **kw,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_profiles_inherit_and_override_without_secrets(admin):
    m = mk_model(
        admin, template_body="lang={{ language }} bright={{ brightness }} pass={{ sip_password }}"
    )
    e = mk_ext(admin)
    set_setting(admin, "provisioning.sip_server", "192.0.2.1")
    p = admin.post(
        "/api/phone-workspace/profiles",
        json={"name": "Офис", "params": {"language": "en", "brightness": 60}},
    ).json()
    d = device(admin, m, e, profile_id=p["id"], params={"brightness": 20})
    with Session(admin.engine) as db:
        context = pv.build_context(db, db.get(Device, d["id"]), db.get(PhoneModel, m["id"]))
        assert context["language"] == "en" and context["brightness"] == 20
    view = admin.get(f"/api/phone-workspace/devices/{d['id']}").json()
    assert view["effective_params"]["brightness"] == 20
    assert "sip_password" not in str(view) and "admin_password_enc" not in str(view)
    assert admin.delete(f"/api/phone-workspace/profiles/{p['id']}").status_code == 409
    assert (
        admin.post(
            "/api/phone-workspace/profiles", json={"name": "X", "params": {"admin_password": "bad"}}
        ).status_code
        == 422
    )
    assert (
        admin.post(
            "/api/phone-workspace/profiles", json={"name": "X", "params": {"vlan_tag": 4095}}
        ).status_code
        == 422
    )
    admin.put(
        f"/api/phone-workspace/profiles/{p['id']}",
        json={"name": "Офис", "params": {"language": "de"}},
    )
    view = admin.get(f"/api/phone-workspace/devices/{d['id']}").json()
    assert view["effective_params"]["language"] == "de"
    assert view["effective_params"]["brightness"] == 20


def test_connect_creates_number_and_assigns_employee_atomically(admin):
    m = mk_model(admin)
    mk_ext(admin)  # creates range
    employee = admin.post("/api/directory", json={"full_name": "Петров"}).json()
    body = {
        "mac": "001565aa0001",
        "model_id": m["id"],
        "new_extension": {"number": "1002", "name": "Петров"},
        "employee_id": employee["id"],
    }
    r = admin.post("/api/phone-workspace/connect", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["number"] == "1002" and "sip_password" not in r.json()
    assert admin.post("/api/phone-workspace/connect", json=body).status_code == 409
    body.update(
        mac="001565aa0002", model_id=9999, new_extension={"number": "1003", "name": "Отмена"}
    )
    assert admin.post("/api/phone-workspace/connect", json=body).status_code in (409, 422)
    assert not admin.get("/api/extensions", params={"q": "1003"}).json()


def test_batch_preview_atomic_capacity_and_staleness(admin):
    m, e = mk_model(admin), mk_ext(admin)
    body = {"rows": [{"mac": "001565aa0001", "model_id": m["id"], "extension_id": e["id"]}]}
    preview = admin.post("/api/phone-workspace/assign", json=body)
    assert preview.status_code == 200, preview.text
    assert not admin.get("/api/devices").json()
    r = admin.post(
        "/api/phone-workspace/assign",
        json={**body, "dry_run": False, "token": preview.json()["token"]},
    )
    assert r.status_code == 200, r.text
    assert len(admin.get("/api/devices").json()) == 1
    assert (
        admin.post(
            "/api/phone-workspace/assign",
            json={**body, "dry_run": False, "token": preview.json()["token"]},
        ).status_code
        == 409
    )
    body["rows"] += [{"mac": "001565aa0002", "model_id": 9999}]
    assert admin.post("/api/phone-workspace/assign", json=body).status_code == 422
    assert len(admin.get("/api/devices").json()) == 1
    with admin.engine.begin() as c:
        c.execute(sa.update(Extension).where(Extension.id == e["id"]).values(max_registrations=1))
    assert (
        admin.post(
            "/api/phone-workspace/assign",
            json={"rows": [{"mac": "001565aa0002", "model_id": m["id"], "extension_id": e["id"]}]},
        ).status_code
        == 409
    )


def test_replacement_preview_preserves_number_and_checks_keys(admin):
    m, e = mk_model(admin), mk_ext(admin)
    d = device(admin, m, e, keys=[{"position": 3, "number": "1002"}])
    small = mk_model(admin, name="Маленький", key_count=1)
    with admin.engine.begin() as c:
        c.execute(sa.update(Extension).where(Extension.id == e["id"]).values(max_registrations=1))
    url = f"/api/phone-workspace/devices/{d['id']}/replace"
    body = {"mac": "001565aa0002", "model_id": small["id"]}
    p = admin.post(url, json=body).json()
    assert len(p["incompatible"]) == 1
    assert len(admin.get("/api/devices").json()) == 1
    assert admin.post(url, json={**body, "dry_run": False, "token": p["token"]}).status_code == 422
    body["drop_incompatible"] = True
    p = admin.post(url, json=body).json()
    r = admin.post(url, json={**body, "dry_run": False, "token": p["token"]})
    assert r.status_code == 200, r.text
    devices = admin.get("/api/devices").json()
    assert len(devices) == 1 and devices[0]["number"] == "1001"
    assert devices[0]["keys"] == [] and devices[0]["mac"].endswith("02")


def test_diagnostics_distinguishes_number_from_device(admin):
    m, e = mk_model(admin), mk_ext(admin)
    d = device(admin, m, e)
    with Session(admin.engine) as db:
        db.add(
            PsContact(
                id="1001;@test",
                endpoint="1001",
                via_addr="192.0.2.10",
                expiration_time=int(clock.utcnow().timestamp()) + 600,
            )
        )
        db.commit()
    url = f"/api/phone-workspace/devices/{d['id']}"
    assert admin.get(url).json()["registration"] == "extension"
    with admin.engine.begin() as c:
        c.execute(sa.update(Device).where(Device.id == d["id"]).values(last_ip="192.0.2.10"))
    assert admin.get(url).json()["registration"] == "matched"
    device(admin, m, e, mac="001565aa0002")
    with admin.engine.begin() as c:
        c.execute(sa.update(Device).values(last_ip="192.0.2.10"))
    assert admin.get(url).json()["registration"] == "extension"


def test_search_and_permissions(admin):
    m, e = mk_model(admin), mk_ext(admin)
    device(admin, m, e)
    assert admin.get("/api/search", params={"q": "00:15:65"}).json()[0]["kind"] == "device"
    assert admin.get("/api/search", params={"q": "Иван"}).json()
    assert not admin.get("/api/search", params={"q": "%"}).json()
    make_user(admin.engine, "reader", role="auditor")
    admin.post("/api/auth/logout")
    login(admin, "reader")
    # Auditor may require MFA; unauthenticated stage must never leak search data.
    assert admin.get("/api/phone-workspace/profiles").status_code in (401, 403)
    r = admin.get("/api/search", params={"q": "1001"})
    assert r.status_code in (401, 403) or r.json() == []


def test_batch_can_swap_full_extensions_and_preview_rolls_back(admin):
    m, a = mk_model(admin), mk_ext(admin)
    b = mk_ext(admin, "1002", "Петров")
    first = device(admin, m, a)
    second = device(admin, m, b, mac="001565aa0002")
    with admin.engine.begin() as c:
        c.execute(sa.update(Extension).values(max_registrations=1))
    body = {
        "rows": [
            {"mac": first["mac"], "model_id": m["id"], "extension_id": b["id"]},
            {"mac": second["mac"], "model_id": m["id"], "extension_id": a["id"]},
        ]
    }
    p = admin.post("/api/phone-workspace/assign", json=body)
    assert p.status_code == 200, p.text
    assert admin.get("/api/devices").json()[0]["number"] == "1001"
    r = admin.post(
        "/api/phone-workspace/assign", json={**body, "dry_run": False, "token": p.json()["token"]}
    )
    assert r.status_code == 200, r.text
    assert [d["number"] for d in admin.get("/api/devices").json()] == ["1002", "1001"]


def test_csv_parsing_is_read_only_and_reports_unknown_rows(admin):
    m, e = mk_model(admin), mk_ext(admin)
    p = admin.post("/api/phone-workspace/profiles", json={"name": "Офис"}).json()
    employee = admin.post(
        "/api/directory", json={"full_name": "Иванов", "number": e["number"]}
    ).json()
    r = admin.post(
        "/api/phone-workspace/assign/parse",
        json={
            "text": f"MAC;Модель;Номер;Сотрудник;Профиль\n001565aa0001;{m['name']};1001;Иванов;Офис"
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["rows"][0]["profile_id"] == p["id"]
    assert r.json()["rows"][0]["employee_id"] == employee["id"]
    assert not admin.get("/api/devices").json()
    r = admin.post(
        "/api/phone-workspace/assign/parse",
        json={"text": "MAC;Модель;Номер\n001565aa0001;нет;9999"},
    )
    assert r.json()["errors"] and not r.json()["rows"]


def test_profile_keys_and_configuration_roundtrip(admin):
    from tests.test_config_export import do_import, export

    m, e = mk_model(admin), mk_ext(admin)
    keys = admin.post(
        "/api/key-templates", json={"name": "Отдел", "items": [{"position": 1, "number": "1002"}]}
    ).json()
    p = admin.post(
        "/api/phone-workspace/profiles",
        json={"name": "Офис", "key_template_id": keys["id"], "params": {"language": "en"}},
    ).json()
    d = device(admin, m, e, profile_id=p["id"], params={"brightness": 30})
    with Session(admin.engine) as db:
        assert (
            pv.effective_keys(db, db.get(Device, d["id"]), db.get(PhoneModel, m["id"]))[0]["number"]
            == "1002"
        )
    blob = export(admin)
    r = do_import(admin, blob, confirm=True)
    assert r.status_code == 200, r.text
    restored = admin.get("/api/devices").json()[0]
    assert restored["profile"] == "Офис" and restored["params"] == {"brightness": 30}


def test_import_old_configuration_defaults_new_device_params(admin):
    from nodus import config_service as cs
    from tests.test_config_export import PASS, do_import, export

    m, e = mk_model(admin), mk_ext(admin)
    device(admin, m, e)
    data = cs.unseal(export(admin), PASS)
    data["sections"].pop("phone_profiles")
    for row in data["sections"]["devices"]:
        row.pop("params")
        row.pop("profile_id")
    r = do_import(admin, cs.seal(data, PASS), confirm=True)
    assert r.status_code == 200, r.text
    assert admin.get("/api/devices").json()[0]["params"] == {}


def test_stale_preview_detects_key_changes_and_replacement_conflict(admin):
    m, e = mk_model(admin), mk_ext(admin)
    d = device(admin, m, e)
    body = {"rows": [{"mac": d["mac"], "model_id": m["id"], "extension_id": e["id"]}]}
    p = admin.post("/api/phone-workspace/assign", json=body).json()
    admin.put(f"/api/devices/{d['id']}/keys", json={"keys": [{"position": 1, "number": "1002"}]})
    assert (
        admin.post(
            "/api/phone-workspace/assign", json={**body, "dry_run": False, "token": p["token"]}
        ).status_code
        == 409
    )
    other = device(admin, m, e, mac="001565aa0002")
    assert (
        admin.post(
            f"/api/phone-workspace/devices/{d['id']}/replace",
            json={"mac": other["mac"], "model_id": m["id"]},
        ).status_code
        == 409
    )
