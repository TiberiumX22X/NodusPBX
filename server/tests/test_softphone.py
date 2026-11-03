import asyncio
import threading

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect
from websockets.asyncio.server import serve

from nodus.models import PsEndpoint
from tests.helpers import login, login_admin, make_user
from tests.test_paging import mk_ext


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    return client


@pytest.fixture()
def upstream(monkeypatch):
    """Поддельный WebSocket Asterisk: отвечает «up:<кадр>» и запоминает подпротокол."""
    box: dict = {"seen": []}
    ready = threading.Event()

    def run():
        async def handler(conn):
            box["proto"] = conn.subprotocol
            async for m in conn:
                box["seen"].append(m)
                await conn.send("up:" + m)

        async def main():
            async with serve(handler, "127.0.0.1", 0, subprotocols=["sip"]) as srv:
                box["port"] = srv.sockets[0].getsockname()[1]
                ready.set()
                await asyncio.sleep(20)

        asyncio.run(main())

    threading.Thread(target=run, daemon=True).start()
    ready.wait(5)
    monkeypatch.setenv("NODUS_ASTERISK_WS", f"ws://127.0.0.1:{box['port']}/ws")
    return box


def web_ext(c, number, webrtc=True):
    e = mk_ext(c, number)
    r = c.put(f"/api/extensions/{e['id']}", json={"number": number, "name": f"Т{number}",
                                                  "webrtc": webrtc})  # fmt: skip
    assert r.status_code == 200, r.text
    assert r.json()["webrtc"] is webrtc
    return e


def test_webrtc_endpoint_settings(admin):
    web_ext(admin, "1001")
    mk_ext(admin, "1002")
    with Session(admin.engine) as db:
        eps = {e.id: e for e in db.scalars(select(PsEndpoint))}
    w, p = eps["1001"], eps["1002"]
    assert (w.webrtc, w.media_encryption, w.use_avpf, w.rtcp_mux, w.ice_support) == (
        "yes", "dtls", "yes", "yes", "yes")  # fmt: skip
    assert (w.dtls_auto_generate_cert, w.dtls_verify, w.dtls_setup) == (
        "yes",
        "fingerprint",
        "actpass",
    )
    assert p.webrtc is None and p.media_encryption == "no" and p.ice_support == "no"


def test_config_only_for_webrtc_extensions(admin):
    web_ext(admin, "1001")
    mk_ext(admin, "1002")
    assert admin.get("/api/softphone/extensions").json() == [{"number": "1001", "name": "Т1001"}]
    r = admin.get("/api/softphone/config", params={"ext": "1001"})
    assert r.status_code == 200
    d = r.json()
    assert d["number"] == "1001" and len(d["password"]) >= 16 and d["realm"]
    assert admin.get("/api/softphone/config", params={"ext": "1002"}).status_code == 404
    assert admin.get("/api/softphone/config", params={"ext": "9"}).status_code == 404


def test_softphone_requires_dispatcher_permission(client, fake_clock):
    make_user(client.engine, "ops", role="operator")
    login(client, "ops")
    assert client.get("/api/softphone/extensions").status_code == 403
    assert client.get("/api/softphone/config", params={"ext": "1"}).status_code == 403
    with pytest.raises(WebSocketDisconnect) as e, client.websocket_connect("/api/softphone/ws"):
        pass
    assert e.value.code == 4403


def test_ws_proxy_relays_frames(admin, upstream):
    with admin.websocket_connect("/api/softphone/ws", subprotocols=["sip"]) as ws:
        ws.send_text("REGISTER")
        assert ws.receive_text() == "up:REGISTER"
    assert upstream["proto"] == "sip" and upstream["seen"] == ["REGISTER"]


def test_ws_proxy_rejects_foreign_origin_and_dead_asterisk(admin, monkeypatch):
    with (
        pytest.raises(WebSocketDisconnect) as e,
        admin.websocket_connect("/api/softphone/ws", headers={"origin": "http://evil.example"}),
    ):
        pass
    assert e.value.code == 4403
    monkeypatch.setenv("NODUS_ASTERISK_WS", "ws://127.0.0.1:1/ws")
    with (
        pytest.raises(WebSocketDisconnect) as e,
        admin.websocket_connect("/api/softphone/ws", subprotocols=["sip"]),
    ):
        pass
    assert e.value.code == 4503
