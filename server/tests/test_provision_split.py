
# ruff: noqa: F811
import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import fw_apply as fw
from nodus import provisioning, tls_service, web_ports
from tests.test_phones import admin, mk_ext, mk_model, phone_net, set_setting  # noqa: F401


def test_http_provisioning_has_no_portal_api_or_schema(admin, phone_net):
    set_setting(admin, "provisioning.sip_server", "pbx.local")
    m, e = mk_model(admin), mk_ext(admin)
    admin.post("/api/devices", json={"mac": "c074ad03e4a1", "model_id": m["id"],
                                    "extension_id": e["id"]})
    response = phone_net.get("/prov/c074ad03e4a1.cfg", headers={"cookie": "nodus_session=invalid"})
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    for path in ("/api/settings", "/api/auth/login", "/api/softphone/config", "/assets/index.js",
                 "/docs", "/openapi.json"):
        assert phone_net.get(path).status_code == 404
    assert admin.get("/prov/c074ad03e4a1.cfg").status_code == 404
    assert phone_net.get("/health").json() == {"ok": True}


def test_port_settings_and_http_only_policy(admin):
    assert admin.put("/api/settings/provisioning.base_url",
                     json={"value": "https://192.168.2.150:8000"}).status_code == 422
    assert admin.put("/api/settings/portal.port", json={"value": 8000}).status_code == 422
    assert admin.put("/api/settings/portal.port", json={"value": 1023}).status_code == 422
    info = admin.get("/api/tls").json()
    assert info["portal_port"] == 8443 and info["provisioning_http_port"] == 8000


def test_port_changes_cannot_lock_out_firewall_admin(admin, monkeypatch):
    monkeypatch.setattr(fw, "read_state", lambda: {"enabled": True})
    response = admin.put("/api/settings/portal.port", json={"value": 9443})
    assert response.status_code == 422 and "сетевой защите" in response.json()["detail"]
    assert admin.put("/api/settings/portal.port", json={"value": 8443}).status_code == 200


def test_runtime_ports_and_root_redirect_use_configured_host(admin, phone_net, tmp_path):
    set_setting(admin, "provisioning.base_url", "http://192.168.2.150:8000")
    with Session(admin.engine) as db:
        web_ports.materialize_provisioning(db, tmp_path / "provision.env")
    assert (tmp_path / "provision.env").read_text() == "NODUS_PROVISION_PORT=8000\n"
    result = phone_net.get("/", headers={"host": "attacker.example"}, follow_redirects=False)
    assert result.headers["location"] == "http://192.168.2.150:8443/"


def test_phone_urls_remain_http_when_portal_tls_is_enabled(admin, phone_net):
    from tests.test_grandstream import gs_model

    set_setting(admin, "provisioning.base_url", "http://192.168.2.150:8000")
    set_setting(admin, "provisioning.sip_server", "192.168.2.150")
    with Session(admin.engine) as db:
        tls_service.row(db).https_enabled = True
        db.commit()
        assert provisioning._directory_url(db) == "http://192.168.2.150:8000/prov/directory.xml"
    model, ext = gs_model(admin, 2), mk_ext(admin)
    assert admin.post("/api/devices", json={"mac": "c074ad03e4a1", "model_id": model["id"],
                                           "extension_id": ext["id"]}).status_code == 201
    result = phone_net.get("/prov/cfgc074ad03e4a1.xml")
    assert result.status_code == 200
    assert "<P212>1</P212>" in result.text  # HTTP config
    assert "<P6767>1</P6767>" in result.text  # HTTP firmware
    assert "<P330>1</P330>" in result.text  # HTTP phonebook
    assert "https://" not in result.text
    result = phone_net.get("/", follow_redirects=False)
    assert result.headers["location"] == "https://192.168.2.150:8443/"


def test_firewall_port_migration_preserves_confirmed_networks(admin, tmp_path, monkeypatch):
    saved = "table inet nodus_fw { ip saddr 192.0.2.0/24 tcp dport 8000 accept; }"
    keep = tmp_path / "firewall.nft"
    keep.write_text(saved)
    monkeypatch.setenv("NODUS_PORT", "8000")
    monkeypatch.setattr(fw, "keep_file", lambda: keep)
    monkeypatch.setattr(fw, "read_state", lambda: {"enabled": True, "state": "confirmed"})
    monkeypatch.setattr(fw, "snapshot", lambda: saved)
    checked, loaded = [], []
    monkeypatch.setattr(fw, "run", lambda *a, **kw: checked.append(kw["stdin"]))
    monkeypatch.setattr(fw, "load_text", loaded.append)
    with Session(admin.engine) as db:
        web_ports.migrate_firewall(db, tmp_path / "backup")
    assert len(checked) == len(loaded) == 1
    assert "ip saddr 192.0.2.0/24 tcp dport { 8000, 8443 } accept" in loaded[0]
    assert (tmp_path / "backup/web-firewall.json").is_file()
    assert keep.read_text() == loaded[0]


def test_pending_firewall_is_not_overwritten(admin, tmp_path, monkeypatch):
    monkeypatch.setattr(fw, "read_state", lambda: {"enabled": True, "state": "pending"})
    with Session(admin.engine) as db, pytest.raises(fw.FwError, match="подтвердите"):
        web_ports.migrate_firewall(db, tmp_path)


def test_migration_preserves_legacy_http_address(fresh_db_url, monkeypatch):
    from alembic import command

    from tests.conftest import alembic_config

    monkeypatch.setenv("NODUS_PORT", "8000")
    cfg = alembic_config(fresh_db_url)
    command.upgrade(cfg, "0067")
    engine = sa.create_engine(fresh_db_url)
    try:
        with engine.begin() as c:
            c.execute(sa.text("UPDATE settings SET value='\"https://192.168.2.150:8000\"'::jsonb "
                              "WHERE key='provisioning.base_url'"))
        command.upgrade(cfg, "0068")
        with engine.connect() as c:
            values = dict(c.execute(sa.text("SELECT key,value FROM settings")).all())
        assert values["provisioning.base_url"] == "http://192.168.2.150:8000"
        assert values["provisioning.http_port"] == 8000 and values["portal.port"] == 8443
        command.downgrade(cfg, "0067")
        with engine.connect() as c:
            assert c.scalar(sa.text("SELECT count(*) FROM settings WHERE key='portal.port'")) == 0
    finally:
        engine.dispose()
