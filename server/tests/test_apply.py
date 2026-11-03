import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import apply_service as ap
from nodus.models import AuditLog
from tests.helpers import login_admin, make_user


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp_path / "state" / "status.json"))
    (tmp_path / "state").mkdir()
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req = req
    client.state = tmp_path / "state" / "status.json"
    return client


def test_status_pending_without_state(env):
    s = env.get("/api/network/apply").json()
    assert s == {
        "helper": True,
        "state": "none",
        "action": None,
        "pending": True,
        "at": None,
        "message": None,
        "progress": None,
    }


def test_request_creates_file_and_audit(env):
    r = env.post("/api/network/apply")
    assert r.status_code == 202 and r.json()["state"] == "running"
    fp = json.loads((env.req / "request").read_text())["fp"]
    assert len(fp) == 16
    assert env.post("/api/network/apply").status_code == 409  # уже запрошено
    with Session(env.engine) as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "network_apply_requested"))


def test_ok_state_clears_pending_until_settings_change(env):
    fp = ap.fingerprint(Session(env.engine))
    env.state.write_text(
        json.dumps({"state": "ok", "applied": fp, "at": "t", "message": "Применено"})
    )
    s = env.get("/api/network/apply").json()
    assert s["state"] == "ok" and s["pending"] is False
    assert env.put("/api/settings/sip.udp_port", json={"value": 5070}).status_code == 200
    assert env.get("/api/network/apply").json()["pending"] is True


def test_non_network_setting_does_not_make_pending(env):
    fp = ap.fingerprint(Session(env.engine))
    env.state.write_text(json.dumps({"state": "ok", "applied": fp}))
    env.put("/api/settings/station.name", json={"value": "Другое"})
    assert env.get("/api/network/apply").json()["pending"] is False


def test_failed_state_shows_message(env):
    env.state.write_text(json.dumps({"state": "failed", "message": "asterisk не запущен"}))
    s = env.get("/api/network/apply").json()
    assert s["state"] == "failed" and "asterisk" in s["message"]


def test_no_helper_gives_503(env, monkeypatch, tmp_path):
    monkeypatch.setenv("NODUS_APPLY_DIR", str(tmp_path / "нет"))
    assert env.get("/api/network/apply").json()["helper"] is False
    assert env.post("/api/network/apply").status_code == 503


def test_needs_permission(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    from tests.helpers import login

    login(client, "op")
    assert client.get("/api/network/apply").status_code in (401, 403)
    assert client.post("/api/network/apply").status_code in (401, 403)


def test_progress_follows_steps_in_helper_log(env):
    log = env.state.with_name("last.log")
    env.state.write_text(json.dumps({"state": "running", "action": "update"}))
    log.write_text("== [3%] Проверка подписи\nшум\n== [30%] Установка новой программы\nещё шум\n")
    j = ap.job()
    assert j["progress"] == {"percent": 30, "stage": "Установка новой программы"}
    env.state.write_text(json.dumps({"state": "ok", "action": "update"}))
    log.write_text("== [88%] Настройка Asterisk\n")
    assert ap.job()["progress"]["percent"] == 100  # успешно завершено
    env.state.write_text(json.dumps({"state": "failed", "action": "update"}))
    assert ap.job()["progress"] == {"percent": 88, "stage": "Настройка Asterisk"}
    (env.req / "request").write_text("{}")  # задание в очереди: прежний ход не показываем
    assert ap.job()["progress"] is None
