import hashlib

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus.models import PsAor, PsAuth, PsEndpoint, PsEndpointIdIp, PsRegistration
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def rows(client, model):
    with Session(client.engine) as db:
        return {r.id: r for r in db.scalars(select(model))}


def mk_ext(c, number="1001", name="Иванов", **kw):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_extension_becomes_endpoint_with_md5_only(admin):
    e = mk_ext(admin, srtp_mode="optional", max_registrations=3)
    ep, aor, auth = (rows(admin, m)["1001"] for m in (PsEndpoint, PsAor, PsAuth))
    assert ep.context == "from-internal" and ep.allow == "alaw,ulaw" and ep.auth == "1001"
    assert ep.media_encryption == "sdes" and ep.media_encryption_optimistic == "yes"
    assert ep.callerid == '"Иванов" <1001>' and aor.max_contacts == 3
    want = hashlib.md5(f"1001:nodus:{e['sip_password']}".encode()).hexdigest()  # noqa: S324
    assert auth.auth_type == "md5" and auth.md5_cred == want and auth.password is None


def test_changes_follow_extension_lifecycle(admin):
    mk_ext(admin)
    mk_ext(admin, "1002", "Петров", tls_mode="required")
    assert set(rows(admin, PsEndpoint)) == {"1001", "1002"}
    assert rows(admin, PsEndpoint)["1002"].transport == "transport-tls"
    eid = next(e["id"] for e in admin.get("/api/extensions").json() if e["number"] == "1001")
    admin.put(
        f"/api/extensions/{eid}", json={"number": "1001", "name": "Иванов", "status": "disabled"}
    )
    assert set(rows(admin, PsEndpoint)) == {"1002"}  # выключенный добавочный не регистрируется
    admin.put(
        f"/api/extensions/{eid}", json={"number": "1001", "name": "Иванов", "status": "active"}
    )
    old = rows(admin, PsAuth)["1001"].md5_cred
    r = admin.post(f"/api/extensions/{eid}/secret")
    assert r.status_code == 200, r.text
    assert rows(admin, PsAuth)["1001"].md5_cred != old  # новый пароль — новый md5
    admin.delete(f"/api/extensions/{eid}")
    assert set(rows(admin, PsEndpoint)) == {"1002"}


def test_settings_change_rebuilds(admin):
    mk_ext(admin)
    admin.put(
        "/api/settings",
        json={"values": {"asterisk.codecs": "ulaw,g722", "asterisk.qualify_seconds": 30}},
    )
    assert rows(admin, PsEndpoint)["1001"].allow == "ulaw,g722"
    assert rows(admin, PsAor)["1001"].qualify_frequency == 30


def test_trunk_endpoint_identify_and_registration(admin):
    t = admin.post("/api/trunks", json={"name": "Провайдер", "host": "10.1.1.1", "port": 5070, "transport": "tcp",
        "codecs": ["alaw"], "auth_user": "u1", "auth_password": "pw1", "register": True}).json()  # fmt: skip
    key = f"trunk-{t['id']}"
    ep, aor, auth = (rows(admin, m)[key] for m in (PsEndpoint, PsAor, PsAuth))
    assert ep.context == "from-trunk" and ep.transport == "transport-tcp" and ep.allow == "alaw"
    assert ep.outbound_auth == key and ep.identify_by == "ip"
    assert aor.contact == "sip:10.1.1.1:5070;transport=tcp"
    assert auth.password == "pw1" and auth.username == "u1"
    assert rows(admin, PsEndpointIdIp)[key].match == "10.1.1.1"
    reg = rows(admin, PsRegistration)[key]
    assert reg.client_uri == "sip:u1@10.1.1.1:5070" and reg.server_uri == "sip:10.1.1.1:5070"
    admin.put(
        f"/api/trunks/{t['id']}", json={"name": "Провайдер", "host": "10.1.1.1", "enabled": False}
    )
    assert key not in rows(admin, PsEndpoint) and not rows(admin, PsRegistration)
    admin.put(f"/api/trunks/{t['id']}", json={"name": "Провайдер", "host": "10.1.1.1", "register": False,
        "auth_user": "u1", "auth_password": "pw1"})  # fmt: skip
    assert not rows(admin, PsRegistration) and key in rows(admin, PsEndpoint)


def test_failed_request_does_not_sync(admin):
    mk_ext(admin)
    before = set(rows(admin, PsEndpoint))
    assert (
        admin.post("/api/extensions", json={"number": "1001", "name": "Дубль"}).status_code == 409
    )
    assert set(rows(admin, PsEndpoint)) == before
