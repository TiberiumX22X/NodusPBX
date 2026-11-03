import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from nodus.models import ApiToken, AuditLog
from nodus.routers import ws as wsmod
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk(admin, **kw):
    body = {"name": "CRM", "permissions": ["reports.view"], **kw}
    r = admin.post("/api/api-tokens", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def bare(client):
    """Тот же сервер, но без cookie: только токен."""
    from fastapi.testclient import TestClient

    from nodus.main import app

    return TestClient(app)


def auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_token_shown_once_hash_stored(admin):
    t = mk(admin)
    assert t["token"].startswith("nodus_") and t["prefix"] == t["token"][:12]
    lst = admin.get("/api/api-tokens").json()
    assert t["token"] not in str(lst) and lst["items"][0]["permissions"] == ["reports.view"]
    with Session(admin.engine) as db:
        row = db.scalar(sa.select(ApiToken))
        assert row.token_hash != t["token"] and t["token"] not in row.token_hash


def test_token_gives_only_its_permissions(admin):
    t = mk(admin)
    c = bare(admin)
    assert c.get("/api/monitor", headers=auth(t["token"])).status_code == 200
    assert c.get("/api/calls", headers=auth(t["token"])).status_code == 200
    assert c.get("/api/users", headers=auth(t["token"])).status_code == 403
    assert c.get("/api/settings", headers=auth(t["token"])).status_code == 403
    assert c.post("/api/api-tokens", headers=auth(t["token"]),
                  json={"name": "x", "permissions": ["reports.view"]}).status_code == 403  # fmt: skip
    assert c.get("/api/monitor").status_code == 401
    assert c.get("/api/monitor", headers=auth("nodus_wrong")).status_code == 401
    # неверный токен не откатывается на cookie
    assert admin.get("/api/monitor", headers=auth("nodus_wrong")).status_code == 401


def test_cannot_grant_admin_or_foreign_permissions(admin):
    for p in ("users.manage", "settings.edit", "nodes.manage", "nope"):
        r = admin.post("/api/api-tokens", json={"name": "bad", "permissions": [p]})
        assert r.status_code == 422, p
    assert admin.post("/api/api-tokens", json={"name": "e", "permissions": []}).status_code == 422
    r = admin.post("/api/api-tokens", json={"name": "n", "permissions": ["reports.view"],
                                            "networks": ["not-a-net"]})  # fmt: skip
    assert r.status_code == 422
    assert admin.post("/api/api-tokens", json={"name": "d", "permissions": ["reports.view"],
                                               "days": 0}).status_code == 422  # fmt: skip


def test_revoke_expiry_and_networks(admin, monkeypatch):
    t = mk(admin, days=1)
    c = bare(admin)
    assert c.get("/api/monitor", headers=auth(t["token"])).status_code == 200
    with admin.engine.begin() as conn:  # срок вышел
        conn.execute(sa.text("UPDATE api_tokens SET expires_at = now() - interval '1 minute'"))
    assert c.get("/api/monitor", headers=auth(t["token"])).status_code == 401  # просрочен
    t2 = mk(admin, name="R")
    assert admin.delete(f"/api/api-tokens/{t2['id']}").json()["revoked"] is True
    assert c.get("/api/monitor", headers=auth(t2["token"])).status_code == 401
    t3 = mk(admin, name="N", networks=["10.20.30.0/24"])
    assert c.get("/api/monitor", headers=auth(t3["token"])).status_code == 401  # адрес не из сети
    from nodus import deps

    monkeypatch.setattr(deps, "client_ip", lambda conn: "10.20.30.77")
    assert c.get("/api/monitor", headers=auth(t3["token"])).status_code == 200  # адрес из сети
    monkeypatch.setattr(deps, "client_ip", lambda conn: "10.20.31.1")
    assert c.get("/api/monitor", headers=auth(t3["token"])).status_code == 401
    assert admin.delete("/api/api-tokens/99999").status_code == 404


def test_token_dies_with_owner_or_lost_permission(admin):
    uid, _ = make_user(admin.engine, "boss2", role="administrator", totp=False)
    t = mk(admin)
    c = bare(admin)
    with admin.engine.begin() as conn:
        conn.execute(sa.text("UPDATE api_tokens SET owner_id = :u"), {"u": uid})
    assert c.get("/api/monitor", headers=auth(t["token"])).status_code == 200
    with admin.engine.begin() as conn:  # роль владельца теряет право
        conn.execute(sa.text(
            "DELETE FROM role_permissions WHERE role_id = (SELECT role_id FROM users WHERE id = :u) "
            "AND permission_id = (SELECT id FROM permissions WHERE code = 'reports.view')"), {"u": uid})  # fmt: skip
    assert c.get("/api/monitor", headers=auth(t["token"])).status_code == 403
    with admin.engine.begin() as conn:
        conn.execute(sa.text("UPDATE users SET is_active = false WHERE id = :u"), {"u": uid})
    assert c.get("/api/monitor", headers=auth(t["token"])).status_code == 401


def test_last_used_and_audit(admin):
    t = mk(admin)
    bare(admin).get("/api/monitor", headers=auth(t["token"]))
    row = admin.get("/api/api-tokens").json()["items"][0]
    assert row["last_used_at"] and row["last_used_ip"]
    admin.delete(f"/api/api-tokens/{t['id']}")
    with Session(admin.engine) as db:
        acts = set(
            db.scalars(sa.select(AuditLog.action).where(AuditLog.action.like("api_token_%")))
        )
    assert acts == {"api_token_created", "api_token_revoked"}


def test_duplicate_name_and_permission_guard(admin):
    mk(admin)
    assert admin.post("/api/api-tokens", json={"name": "CRM", "permissions": ["reports.view"]}
                      ).status_code == 409  # fmt: skip


def test_non_admin_cannot_manage_tokens(client):
    make_user(client.engine, "op")
    login(client, "op")
    assert client.get("/api/api-tokens").status_code == 403
    assert client.post("/api/api-tokens", json={"name": "x", "permissions": ["reports.view"]}
                       ).status_code == 403  # fmt: skip


# ---- WebSocket --------------------------------------------------------------------------------


@pytest.fixture()
def fast(monkeypatch):
    monkeypatch.setattr(wsmod, "INTERVAL", 0.05)
    monkeypatch.setattr(wsmod, "RECHECK", 0.2)


def test_ws_needs_login_and_same_origin(admin, fast):
    c = bare(admin)
    with pytest.raises(WebSocketDisconnect) as e, c.websocket_connect("/api/ws"):
        pass
    assert e.value.code == 4401
    with (
        pytest.raises(WebSocketDisconnect) as e,
        admin.websocket_connect("/api/ws", headers={"origin": "http://evil.example"}),
    ):
        pass
    assert e.value.code == 4403
    with admin.websocket_connect("/api/ws", headers={"origin": "http://testserver"}) as ws:
        assert ws.receive_json()["type"] == "monitor"


def test_ws_sends_snapshot_then_only_changes(admin, fast):
    admin.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    with admin.websocket_connect("/api/ws") as ws:
        first = ws.receive_json()
        assert first["type"] == "monitor" and first["data"]["summary"]["extensions"] == 0
        assert ws.receive_json() == {"type": "events", "open": 0}
        admin.post("/api/extensions", json={"number": "1001", "name": "Иванов"})
        msg = ws.receive_json()
        assert msg["type"] == "monitor" and msg["data"]["summary"]["extensions"] == 1
        with Session(admin.engine) as db:
            from nodus import events_service

            events_service.emit(db, "t", "x", "проверка")
            db.commit()
        assert ws.receive_json() == {"type": "events", "open": 1}


def test_ws_with_token_and_permission(admin, fast):
    t = mk(admin)
    c = bare(admin)
    with c.websocket_connect("/api/ws", headers=auth(t["token"])) as ws:
        assert ws.receive_json()["type"] == "monitor"  # без audit.view событий нет в ленте
    t2 = mk(admin, name="P", permissions=["antifraud.view"])
    with (
        pytest.raises(WebSocketDisconnect) as e,
        c.websocket_connect("/api/ws", headers=auth(t2["token"])),
    ):
        pass
    assert e.value.code == 4403


def test_ws_closes_when_session_is_revoked(admin, fast):
    with admin.websocket_connect("/api/ws") as ws:
        ws.receive_json()
        with admin.engine.begin() as c:
            c.execute(sa.text("UPDATE sessions SET revoked_at = now()"))
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(200):
                ws.receive_json()
        assert e.value.code == 4401


def test_ws_connection_limit(admin, fast, monkeypatch):
    monkeypatch.setattr(wsmod, "MAX_CLIENTS", 1)
    with admin.websocket_connect("/api/ws") as ws:
        ws.receive_json()
        with pytest.raises(WebSocketDisconnect) as e, admin.websocket_connect("/api/ws"):
            pass
        assert e.value.code == 4429
