import socket
import threading

import pytest

from nodus import routing_service as rs
from nodus.trunk_probe import probe
from tests.helpers import PASSWORD, login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk_trunk(c, name="Ростелеком", **kw):
    body = {"name": name, "host": "10.1.1.1", "codecs": ["alaw", "ulaw"], **kw}
    r = c.post("/api/trunks", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def mk_ext(c, number="1001", name="Иванов"):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def test_mask_matching():
    assert rs.mask_matches("8347XXXXXX", "8347123456")
    assert not rs.mask_matches("8347XXXXXX", "834712345")
    assert not rs.mask_matches("1001", "1002")


def test_trunk_crud_and_password_hidden(admin):
    t = mk_trunk(admin, auth_user="u1", auth_password="s3cret")
    assert t["has_password"] is True and "auth_password" not in t
    assert "s3cret" not in admin.get("/api/trunks").text
    body = {"name": "Ростелеком", "host": "10.1.1.2", "port": 5061, "transport": "tcp"}
    r = admin.put(f"/api/trunks/{t['id']}", json=body)  # пароль не передан — не менять
    assert r.status_code == 200 and r.json()["has_password"] is True
    r = admin.put(f"/api/trunks/{t['id']}", json={**body, "auth_password": ""})
    assert r.json()["has_password"] is False
    assert (
        admin.post("/api/trunks", json={"name": "Ростелеком", "host": "1.1.1.1"}).status_code == 409
    )
    for bad in ({"host": "bad host!"}, {"port": 0}, {"transport": "ws"}, {"codecs": ["а б"]},
                {"max_channels": 0}):  # fmt: skip
        r = admin.post("/api/trunks", json={"name": "Т2", "host": "1.1.1.1", **bad})
        assert r.status_code == 422, bad
    assert admin.delete(f"/api/trunks/{t['id']}").status_code == 200
    assert mk_trunk(admin)["id"] != t["id"]  # имя освободилось


def test_probe_udp_answer_and_silence():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]

    def serve():
        data, addr = sock.recvfrom(4096)
        assert data.startswith(b"OPTIONS")
        sock.sendto(b"SIP/2.0 200 OK\r\n\r\n", addr)

    th = threading.Thread(target=serve)
    th.start()
    ok, note = probe("127.0.0.1", port, "udp", timeout=2.0)
    th.join()
    sock.close()
    assert ok, note
    silent = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    silent.bind(("127.0.0.1", 0))
    ok, note = probe("127.0.0.1", silent.getsockname()[1], "udp", timeout=0.3)
    silent.close()
    assert not ok and note


def test_probe_tcp():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    ok, _ = probe("127.0.0.1", srv.getsockname()[1], "tcp", timeout=1.0)
    port = srv.getsockname()[1]
    srv.close()
    assert ok
    ok, _ = probe("127.0.0.1", port, "tcp", timeout=0.5)
    assert not ok


def test_check_endpoint_records_result(admin, monkeypatch):
    t = mk_trunk(admin)
    monkeypatch.setattr("nodus.routers.routing.probe", lambda *a, **k: (True, "Ответил на OPTIONS"))
    r = admin.post(f"/api/trunks/{t['id']}/check").json()
    assert r["last_check_ok"] is True and r["last_check_note"] == "Ответил на OPTIONS"
    assert r["last_check_at"]


def test_inbound_routes_order_and_match(admin):
    t = mk_trunk(admin)
    e1, e2 = mk_ext(admin), mk_ext(admin, "1002", "Петров")
    g = admin.post("/api/groups", json={"name": "Склад"}).json()
    a = admin.post(
        "/api/inbound-routes",
        json={
            "pattern": "83476XXXXX",
            "trunk_id": t["id"],
            "dest_type": "group",
            "group_id": g["id"],
        },
    ).json()
    b = admin.post(
        "/api/inbound-routes",
        json={"pattern": "834761111x", "dest_type": "extension", "extension_id": e1["id"]},
    ).json()
    assert a["position"] == 1 and b["position"] == 2 and b["pattern"] == "834761111X"
    assert a["kind"] == "mask"
    got = admin.get("/api/routes/check-inbound", params={"number": "8347611111"}).json()
    assert got["matched"] and "Иванов" in got["destination"]  # правило 1 требует свой транк
    got = admin.get(
        "/api/routes/check-inbound", params={"number": "8347611111", "trunk_id": t["id"]}
    ).json()
    assert "Склад" in got["destination"]
    order = admin.put("/api/inbound-routes-order", json={"ids": [b["id"], a["id"]]}).json()
    assert [r["id"] for r in order] == [b["id"], a["id"]]
    got = admin.get(
        "/api/routes/check-inbound", params={"number": "8347611111", "trunk_id": t["id"]}
    ).json()
    assert "Иванов" in got["destination"]
    assert admin.put("/api/inbound-routes-order", json={"ids": [a["id"]]}).status_code == 422
    assert not admin.get("/api/routes/check-inbound", params={"number": "5"}).json()["matched"]
    # проверки
    base = {"pattern": "123", "dest_type": "extension"}
    assert admin.post("/api/inbound-routes", json=base).status_code == 422
    assert (
        admin.post(
            "/api/inbound-routes", json={**base, "pattern": "12a", "extension_id": e2["id"]}
        ).status_code
        == 422
    )
    assert admin.post("/api/inbound-routes", json={**base, "dest_type": "ivr"}).status_code == 422
    r = admin.put(f"/api/inbound-routes/{a['id']}", json={**base, "extension_id": e2["id"]})
    assert r.status_code == 200 and r.json()["group_id"] is None
    assert admin.delete(f"/api/inbound-routes/{a['id']}").status_code == 200


def test_outbound_longest_prefix_and_rewrite(admin):
    t1, t2 = mk_trunk(admin), mk_trunk(admin, "Резерв")
    mk_ext(admin)
    r1 = admin.post(
        "/api/outbound-routes",
        json={"prefix": "8", "strip_digits": 1, "add_prefix": "7", "trunk_id": t1["id"]},
    )
    assert r1.status_code == 201, r1.text
    admin.post(
        "/api/outbound-routes",
        json={"prefix": "8800", "trunk_id": t2["id"], "backup_trunk_id": t1["id"]},
    )
    res = admin.get(
        "/api/routes/check-outbound", params={"caller": "1001", "dialled": "89121234567"}
    )
    body = res.json()
    assert body["trunk"] == "Ростелеком" and body["number"] == "79121234567"
    body = admin.get(
        "/api/routes/check-outbound", params={"caller": "1001", "dialled": "88001234567"}
    ).json()
    assert body["trunk"] == "Резерв" and body["backup_trunk"] == "Ростелеком"
    assert body["number"] == "88001234567"
    body = admin.get(
        "/api/routes/check-outbound", params={"caller": "1001", "dialled": "1002"}
    ).json()
    assert body["route"] is None and "Внутренний" in body["note"]
    body = admin.get(
        "/api/routes/check-outbound", params={"caller": "1001", "dialled": "5551"}
    ).json()
    assert body["route"] is None
    assert (
        admin.get("/api/routes/check-outbound", params={"caller": "x", "dialled": "1"}).status_code
        == 422
    )


def test_outbound_validation_and_trunk_in_use(admin):
    t1, t2 = mk_trunk(admin), mk_trunk(admin, "Второй")
    base = {"prefix": "9", "trunk_id": t1["id"]}
    assert admin.post("/api/outbound-routes", json={**base, "strip_digits": 2}).status_code == 422
    assert (
        admin.post("/api/outbound-routes", json={**base, "backup_trunk_id": t1["id"]}).status_code
        == 422
    )
    assert admin.post("/api/outbound-routes", json={**base, "trunk_id": 9999}).status_code == 422
    assert admin.post("/api/outbound-routes", json={**base, "prefix": "9a"}).status_code == 422
    ok = admin.post("/api/outbound-routes", json={**base, "backup_trunk_id": t2["id"]})
    assert ok.status_code == 201
    assert admin.post("/api/outbound-routes", json=base).status_code == 409
    assert admin.delete(f"/api/trunks/{t1['id']}").status_code == 409
    assert admin.delete(f"/api/trunks/{t2['id']}").status_code == 409  # резервный тоже занят
    assert admin.delete(f"/api/outbound-routes/{ok.json()['id']}").status_code == 200
    assert admin.delete(f"/api/trunks/{t1['id']}").status_code == 200


def test_disabled_trunk_not_usable(admin):
    t = mk_trunk(admin)
    mk_ext(admin)
    admin.post("/api/outbound-routes", json={"prefix": "8", "trunk_id": t["id"]})
    admin.put(
        f"/api/trunks/{t['id']}", json={"name": t["name"], "host": t["host"], "enabled": False}
    )
    body = admin.get(
        "/api/routes/check-outbound", params={"caller": "1001", "dialled": "8912"}
    ).json()
    assert body["usable"] is False


def test_permissions(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    for path in ("/api/trunks", "/api/inbound-routes", "/api/outbound-routes"):
        assert client.get(path).status_code == 403, path
    assert client.post("/api/trunks", json={"name": "x", "host": "1.1.1.1"}).status_code == 403
    assert PASSWORD
