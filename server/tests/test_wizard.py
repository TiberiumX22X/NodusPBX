import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import cli, wizard_service
from nodus.models import AuditLog, Extension, User
from nodus.settings_store import get_setting

from .helpers import login, make_user

GOOD = "Pervyi-Zapusk-77!"


@pytest.fixture()
def setup(client, monkeypatch):
    monkeypatch.setenv(
        "NODUS_DATABASE_URL", client.engine.url.render_as_string(hide_password=False)
    )
    wizard_service.reset_limits()
    monkeypatch.setattr(wizard_service, "interfaces", lambda: [
        {"name": "eth0", "address": "10.20.30.40", "network": "10.20.30.0/24"}])  # fmt: skip
    monkeypatch.setattr(wizard_service, "asterisk_version", lambda: "Asterisk 22.5.2")
    code = wizard_service.new_code(Session(client.engine))
    assert code
    client.code = code
    client.h = {"X-Setup-Token": code}
    return client


def test_status_open_on_fresh_station(client):
    assert client.get("/api/setup/status").json() == {"open": True}


def test_closed_if_users_exist(client):
    make_user(client.engine, "boss", role="administrator")
    assert client.get("/api/setup/status").json() == {"open": False}
    assert client.get("/api/setup/state").status_code == 410


def test_migration_closes_wizard_when_admin_exists(migrated_engine, fresh_db_url):
    # станция, обновлённая со старой версии: администратор уже есть
    import sqlalchemy as sa
    from alembic import command

    from .conftest import alembic_config

    cfg = alembic_config(fresh_db_url)
    command.downgrade(cfg, "0029")
    with migrated_engine.begin() as conn:  # столбцы новее 0029 в старой схеме не существуют
        conn.execute(sa.text(
            "INSERT INTO users (login, password_hash, role_id, is_active, failed_attempts, "
            "must_change_password, password_changed_at) SELECT 'boss', 'x', id, true, 0, false, "
            "now() FROM roles WHERE name = 'administrator'"))  # fmt: skip
    command.upgrade(cfg, "head")
    with Session(migrated_engine) as db:
        assert get_setting(db, "wizard.completed") is True
        assert db.scalar(sa.text("select count(*) from settings where key like 'wizard.%'")) == 2


def test_no_code_no_access(setup):
    c = setup
    assert c.get("/api/setup/state").status_code == 401
    assert (
        c.get("/api/setup/state", headers={"X-Setup-Token": "AAAA-BBBB-CCCC-DDDD"}).status_code
        == 401
    )
    assert c.get("/api/setup/state", headers=c.h).status_code == 200


def test_code_format_is_forgiving(setup):
    c = setup
    h = {"X-Setup-Token": c.code.lower().replace("-", " ")}
    assert c.post("/api/setup/check", headers=h).status_code == 204


def test_bruteforce_is_throttled(setup):
    c = setup
    for _ in range(wizard_service.MAX_FAILS):
        assert c.post("/api/setup/check", headers={"X-Setup-Token": "WRONG"}).status_code == 401
    assert c.post("/api/setup/check", headers={"X-Setup-Token": "WRONG"}).status_code == 429
    assert c.post("/api/setup/check", headers=c.h).status_code == 429  # даже верный код ждёт


def test_throttle_expires(setup, fake_clock):
    c = setup
    for _ in range(wizard_service.MAX_FAILS):
        c.post("/api/setup/check", headers={"X-Setup-Token": "WRONG"})
    fake_clock.advance(601)
    assert c.post("/api/setup/check", headers=c.h).status_code == 204


def test_new_code_replaces_old(setup):
    c = setup
    old = dict(c.h)
    assert wizard_service.new_code(Session(c.engine))
    assert c.post("/api/setup/check", headers=old).status_code == 401


def test_state_has_detected_values(setup):
    d = setup.get("/api/setup/state", headers=setup.h).json()
    assert d["detect"]["interfaces"][0]["address"] == "10.20.30.40"
    assert d["detect"]["asterisk"] == "Asterisk 22.5.2"
    assert "Asia/Yekaterinburg" in d["detect"]["timezones"]
    assert d["values"]["sip.udp_port"] == 5060
    assert "wizard.token_hash" not in d["values"]


def test_settings_validated_like_in_portal(setup):
    c = setup
    r = c.put("/api/setup/settings", headers=c.h, json={"values": {"network.sip_bind": "не адрес"}})
    assert r.status_code == 422
    r = c.put("/api/setup/settings", headers=c.h, json={"values": {
        "station.name": "Салават", "network.sip_bind": "10.20.30.40",
        "network.local_nets": ["10.20.30.0/24"]}})  # fmt: skip
    assert r.status_code == 200
    with Session(c.engine) as db:
        assert get_setting(db, "station.name") == "Салават"
        a = db.scalar(select(AuditLog).where(AuditLog.action == "setting_changed"))
        assert a.user_id is None


def test_wizard_cannot_touch_other_settings(setup):
    c = setup
    for key, val in (("auth.session_ttl_minutes", 5), ("wizard.completed", True)):
        r = c.put("/api/setup/settings", headers=c.h, json={"values": {key: val}})
        assert r.status_code == 422


def test_ranges_add_and_delete(setup):
    c = setup
    r = c.post("/api/setup/ranges", headers=c.h, json={"range_start": "100", "range_end": "199"})
    assert r.status_code == 201
    r2 = c.post("/api/setup/ranges", headers=c.h, json={"range_start": "150", "range_end": "250"})
    assert r2.status_code == 409
    assert c.delete(f"/api/setup/ranges/{r.json()['id']}", headers=c.h).status_code == 200


def test_batch_without_ranges_fails(setup):
    c = setup
    r = c.post("/api/setup/extensions", headers=c.h, json={"start": "100", "count": 5})
    assert r.status_code == 422
    assert "Свободно только 0" in r.json()["detail"]


def test_batch_creates_numbers_skipping_busy(setup):
    c = setup
    c.post("/api/setup/ranges", headers=c.h, json={"range_start": "100", "range_end": "119"})
    c.post("/api/setup/ranges", headers=c.h, json={"range_start": "200", "range_end": "219"})
    with Session(c.engine) as db:
        db.add(Extension(number="102", name="Занят", max_registrations=1))
        db.commit()
    p = c.post(
        "/api/setup/extensions/preview", headers=c.h, json={"start": "100", "count": 5}
    ).json()
    assert p["numbers"] == ["100", "101", "103", "104", "105"]
    assert p["free"] == 39
    r = c.post("/api/setup/extensions", headers=c.h, json={
        "start": "100", "count": 5, "name_template": "Телефон {n}"})  # fmt: skip
    assert r.status_code == 201
    assert r.json() == {"created": 5, "first": "100", "last": "105"}
    with Session(c.engine) as db:
        got = {e.number: e.name for e in db.scalars(select(Extension))}
        assert got["103"] == "Телефон 103"
        assert "106" not in got


def test_batch_jumps_between_ranges(setup):
    c = setup
    c.post("/api/setup/ranges", headers=c.h, json={"range_start": "100", "range_end": "101"})
    c.post("/api/setup/ranges", headers=c.h, json={"range_start": "200", "range_end": "202"})
    r = c.post("/api/setup/extensions", headers=c.h, json={"start": "100", "count": 5})
    assert r.status_code == 201
    with Session(c.engine) as db:
        assert sorted(db.scalars(select(Extension.number))) == ["100", "101", "200", "201", "202"]


def test_batch_limit_is_only_free_numbers(setup):
    c = setup
    c.post("/api/setup/ranges", headers=c.h, json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/setup/extensions", headers=c.h, json={"start": "1000", "count": 1001})
    assert r.status_code == 422 and "Свободно только 1000" in r.json()["detail"]
    with Session(c.engine) as db:
        assert not db.scalars(select(Extension)).first()  # ничего не создано
    r = c.post("/api/setup/extensions", headers=c.h, json={"start": "1000", "count": 1000})
    assert r.status_code == 201
    with Session(c.engine) as db:
        assert len(list(db.scalars(select(Extension)))) == 1000


def test_batch_returns_no_passwords(setup):
    c = setup
    c.post("/api/setup/ranges", headers=c.h, json={"range_start": "100", "range_end": "110"})
    r = c.post("/api/setup/extensions", headers=c.h, json={"start": "100", "count": 2})
    assert "password" not in r.text.lower()


def test_finish_creates_admin_and_closes(setup):
    c = setup
    r = c.post("/api/setup/finish", headers=c.h, json={
        "login": "boss", "full_name": "Мусин Р.И.", "password": "short"})  # fmt: skip
    assert r.status_code == 422  # политика паролей
    r = c.post("/api/setup/finish", headers=c.h, json={
        "login": "boss", "full_name": "Мусин Р.И.", "password": GOOD})  # fmt: skip
    assert r.status_code == 201
    assert c.get("/api/setup/status").json() == {"open": False}
    assert c.get("/api/setup/state", headers=c.h).status_code == 410
    with Session(c.engine) as db:
        u = db.scalar(select(User).where(User.login == "boss"))
        assert u.must_change_password is False and u.full_name == "Мусин Р.И."
        assert get_setting(db, "wizard.token_hash") == ""
        assert db.scalar(select(AuditLog).where(AuditLog.action == "admin_created_wizard"))
    rr = login(c, "boss", GOOD)
    assert rr.json()["status"] == "mfa_enroll_required"  # второй фактор — при первом входе


def test_finish_rejects_bad_login(setup):
    c = setup
    r = c.post("/api/setup/finish", headers=c.h, json={"login": "a b", "password": GOOD})
    assert r.status_code == 422


def test_cli_setup_code(client, monkeypatch, capsys):
    monkeypatch.setenv(
        "NODUS_DATABASE_URL", client.engine.url.render_as_string(hide_password=False)
    )
    assert cli.main(["setup-code"]) == 0
    code = capsys.readouterr().out.strip()
    assert len(code) == 19 and code.count("-") == 3
    assert client.post("/api/setup/check", headers={"X-Setup-Token": code}).status_code == 204
    make_user(client.engine, "boss", role="administrator")
    with pytest.raises(SystemExit):
        cli.main(["setup-code"])


def test_wizard_settings_not_editable_in_portal(client, fake_clock):
    from .helpers import login_admin

    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    r = client.put("/api/settings/wizard.completed", json={"value": True})
    assert r.status_code == 422


def test_finish_requests_apply_when_helper_present(setup, tmp_path, monkeypatch):
    c = setup
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    r = c.post("/api/setup/finish", headers=c.h, json={"login": "boss", "password": GOOD})
    assert r.status_code == 201 and r.json()["apply"] == "requested"
    assert (req / "request").exists()


def test_finish_without_helper_says_unavailable(setup, tmp_path, monkeypatch):
    c = setup
    monkeypatch.setenv("NODUS_APPLY_DIR", str(tmp_path / "нет"))
    r = c.post("/api/setup/finish", headers=c.h, json={"login": "boss", "password": GOOD})
    assert r.status_code == 201 and r.json()["apply"] == "unavailable"


def test_wizard_can_choose_http_mode(setup):
    c = setup
    r = c.put("/api/setup/settings", headers=c.h, json={"values": {"auth.cookie_secure": False}})
    assert r.status_code == 200
    with Session(c.engine) as db:
        assert get_setting(db, "auth.cookie_secure") is False
