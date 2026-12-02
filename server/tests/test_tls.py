import json
from datetime import timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from sqlalchemy import text
from sqlalchemy.orm import Session

from nodus import clock
from nodus import tls_service as tls
from tests.helpers import login_admin, make_user


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp_path / "st.json"))
    monkeypatch.setenv("NODUS_TLS_DIR", str(tmp_path / "tls"))
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.tmp = req, tmp_path
    return client


def make_pair(cn="pbx.local", days=30, key=None, signer=None):
    key = key or rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = clock.utcnow()
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=max(1, 2 - days))).not_valid_after(now + timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(cn)]), critical=False)
        .sign(signer or key, hashes.SHA256())
    )  # fmt: skip
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    kpem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()  # fmt: skip
    return pem, kpem, key


def test_initial_state(env):
    s = env.get("/api/tls").json()
    assert s["has_cert"] is False and s["https_enabled"] is False and s["helper"] is True
    assert env.post("/api/tls/enable").status_code == 409


def test_selfsigned_created_with_sans_and_key_encrypted(env):
    r = env.post(
        "/api/tls/selfsigned", json={"cn": "pbx.local", "sans": ["10.0.0.1", "pbx"], "days": 365}
    )
    assert r.status_code == 200, r.text
    i = r.json()
    assert i["has_cert"] and i["self_signed"] and set(i["sans"]) >= {"pbx.local", "10.0.0.1", "pbx"}
    assert 360 <= i["days_left"] <= 365 and len(i["fingerprint"]) == 95
    with env.engine.begin() as c:
        enc = c.execute(text("SELECT key_enc FROM tls_certificate")).scalar()
    assert "PRIVATE KEY" not in enc
    assert "PRIVATE KEY" not in json.dumps(i)


@pytest.mark.parametrize("body", [{"cn": "bad name"}, {"cn": "x", "sans": ["a b"]},
                                  {"cn": "x", "days": 0}, {"cn": "x", "days": 99999}])  # fmt: skip
def test_selfsigned_validation(env, body):
    assert env.post("/api/tls/selfsigned", json=body).status_code == 422


def test_csr_then_signed_flow(env):
    r = env.post(
        "/api/tls/csr", json={"cn": "pbx.local", "sans": ["10.0.0.1"], "org": "Салаватстекло"}
    )
    assert r.status_code == 200
    req = x509.load_pem_x509_csr(r.json()["csr"].encode())
    assert req.is_signature_valid
    assert env.get("/api/tls").json()["pending_csr"] is True
    # «УЦ» подписывает тот же открытый ключ
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = clock.utcnow()
    cert = (
        x509.CertificateBuilder().subject_name(req.subject)
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "CA")]))
        .public_key(req.public_key()).serial_number(1)
        .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=90))
        .sign(ca_key, hashes.SHA256())
    )  # fmt: skip
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    r = env.post("/api/tls/signed", json={"cert_pem": pem})
    assert r.status_code == 200 and r.json()["source"] == "csr" and r.json()["pending_csr"] is False
    # чужой сертификат не подходит
    env.post("/api/tls/csr", json={"cn": "pbx.local"})
    other, _, _ = make_pair()
    assert env.post("/api/tls/signed", json={"cert_pem": other}).status_code == 422


def test_signed_without_csr_refused(env):
    pem, _, _ = make_pair()
    assert env.post("/api/tls/signed", json={"cert_pem": pem}).status_code == 422


def test_upload_pair_checks_key_expiry_and_garbage(env):
    pem, kpem, _ = make_pair()
    assert env.post("/api/tls/upload", json={"cert_pem": pem, "key_pem": kpem}).status_code == 200
    _, other_key, _ = make_pair()
    assert (
        env.post("/api/tls/upload", json={"cert_pem": pem, "key_pem": other_key}).status_code == 422
    )
    exp, ekey, _ = make_pair(days=-5)
    r = env.post("/api/tls/upload", json={"cert_pem": exp, "key_pem": ekey})
    assert r.status_code == 422 and "истёк" in r.json()["detail"]
    assert (
        env.post("/api/tls/upload", json={"cert_pem": "хлам", "key_pem": kpem}).status_code == 422
    )
    assert env.post("/api/tls/upload", json={"cert_pem": pem, "key_pem": "хлам"}).status_code == 422


def test_enable_requests_apply_and_disable_resets_cookie_secure(env):
    env.post("/api/tls/selfsigned", json={"cn": "pbx.local"})
    r = env.post("/api/tls/enable")
    assert r.status_code == 202
    assert json.loads((env.req / "request").read_text()) == {"action": "tls-apply", "enable": True}
    (env.req / "request").unlink()
    with env.engine.begin() as c:
        c.execute(text("UPDATE settings SET value='true' WHERE key='auth.cookie_secure'"))
    assert env.post("/api/tls/disable").status_code == 202
    assert json.loads((env.req / "request").read_text()) == {"action": "tls-apply", "enable": False}
    with env.engine.begin() as c:
        v = c.execute(text("SELECT value FROM settings WHERE key='auth.cookie_secure'")).scalar()
    assert v is False


def test_cannot_delete_while_https_enabled(env):
    env.post("/api/tls/selfsigned", json={"cn": "pbx.local"})
    with Session(env.engine) as db:
        tls.set_enabled(db, True)
        db.commit()
    assert env.delete("/api/tls").status_code == 422
    with Session(env.engine) as db:
        tls.set_enabled(db, False)
        db.commit()
    assert env.delete("/api/tls").json()["has_cert"] is False


def test_materialize_writes_files_and_ssl_args(env):
    d = env.tmp / "tls"
    with Session(env.engine) as db:
        assert tls.materialize(db, d) is False
        assert (d / "uvicorn.env").read_text() == "NODUS_PORT=8443\nNODUS_SSL_ARGS=\n"
        tls.selfsigned(db, "pbx.local", [], 30)
        db.flush()
        tls.materialize(db, d)
        assert (d / "uvicorn.env").read_text() == "NODUS_PORT=8443\nNODUS_SSL_ARGS=\n"
        tls.set_enabled(db, True)
        assert tls.materialize(db, d) is True
        assert (d / "key.pem").read_text().startswith("-----BEGIN PRIVATE KEY")
        assert ((d / "key.pem").stat().st_mode & 0o777) == 0o640
        assert (
            f"--ssl-keyfile {d / 'key.pem'} --ssl-certfile {d / 'cert.pem'}"
            in (d / "uvicorn.env").read_text()
        )
        db.rollback()


def test_expiry_events(env):
    from sqlalchemy import select

    from nodus.models import Event

    pem, kpem, _ = make_pair(days=10)
    env.post("/api/tls/upload", json={"cert_pem": pem, "key_pem": kpem})
    with Session(env.engine) as db:
        tls.check_expiry(db)
        db.commit()
        ev = db.scalar(select(Event).where(Event.code == "tls_expiring"))
        assert ev is not None and ev.level == "warning"
    pem, kpem, _ = make_pair(days=200)
    env.post("/api/tls/upload", json={"cert_pem": pem, "key_pem": kpem})
    with Session(env.engine) as db:
        tls.check_expiry(db)
        db.commit()
        assert db.scalar(select(Event).where(Event.code == "tls_expiring")).resolved_at is not None
