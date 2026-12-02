"""Сертификат станции: самоподписанный, запрос в удостоверяющий центр (CSR) или загрузка своего.

Сертификат и зашифрованный ключ лежат в таблице tls_certificate (одна строка) и реплицируются на
второй узел. Файлы на диск кладёт `nodus-cli tls-sync` от root при запуске службы портала и при
применении: так после переключения узлов у нового главного сертификат уже есть. Один сертификат
служит и порталу (HTTPS), и SIP TLS Asterisk.
"""

from __future__ import annotations

import ipaddress
import os
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock, security
from nodus.models import TlsCertificate

WARN_DAYS = 30
MAX_DAYS = 3650
NAME_RE = re.compile(r"[A-Za-z0-9*._-]{1,253}")


class TlsError(Exception):
    pass


def tls_dir() -> Path:
    return Path(os.environ.get("NODUS_TLS_DIR", "/etc/nodus/tls"))


def row(db: Session) -> TlsCertificate:
    r = db.scalar(select(TlsCertificate))
    if r is None:  # pragma: no cover — строка создаётся миграцией
        r = TlsCertificate(id=1)
        db.add(r)
        db.flush()
    return r


def parse_sans(values: list[str]) -> list[x509.GeneralName]:
    out: list[x509.GeneralName] = []
    seen: set[str] = set()
    for v in values:
        v = v.strip()
        if not v or v in seen:
            continue
        seen.add(v)
        try:
            out.append(x509.IPAddress(ipaddress.ip_address(v)))
        except ValueError:
            if not NAME_RE.fullmatch(v):
                raise TlsError(f"Недопустимое имя или адрес: «{v}»") from None
            out.append(x509.DNSName(v))
    return out


def _name(cn: str, org: str = "") -> x509.Name:
    if not NAME_RE.fullmatch(cn):
        raise TlsError("Общее имя (CN): латиница, цифры, точка, дефис, не длиннее 253")
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, cn)]
    if org:
        if len(org) > 64 or any(c in org for c in '\n\r,+"\\<>;='):
            raise TlsError("Организация: до 64 знаков без служебных символов")
        attrs.insert(0, x509.NameAttribute(NameOID.ORGANIZATION_NAME, org))
    return x509.Name(attrs)


def _new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _key_pem(key: Any) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def _fingerprint(cert: x509.Certificate) -> str:
    h = cert.fingerprint(hashes.SHA256()).hex().upper()
    return ":".join(h[i : i + 2] for i in range(0, len(h), 2))


def _same_key(cert: x509.Certificate, key: Any) -> bool:
    fmt = (serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return cert.public_key().public_bytes(*fmt) == key.public_key().public_bytes(*fmt)


def _load_key(pem: str) -> Any:
    try:
        return serialization.load_pem_private_key(pem.encode(), password=None)
    except TypeError:
        raise TlsError("Ключ защищён паролем: загрузите ключ без пароля") from None
    except ValueError:
        raise TlsError("Не удалось прочитать закрытый ключ (нужен PEM)") from None


def _load_cert(pem: str) -> x509.Certificate:
    try:
        return x509.load_pem_x509_certificate(pem.encode())
    except ValueError:
        raise TlsError("Не удалось прочитать сертификат (нужен PEM)") from None


def _chain(pem: str) -> list[x509.Certificate]:
    pem = (pem or "").strip()
    if not pem:
        return []
    try:
        certs = x509.load_pem_x509_certificates(pem.encode())
    except ValueError:
        raise TlsError("Не удалось прочитать цепочку сертификатов (нужен PEM)") from None
    return certs


def _store(db: Session, cert: x509.Certificate, key: Any, chain: str, source: str) -> None:
    now = clock.utcnow()
    if cert.not_valid_after_utc <= now:
        raise TlsError("Срок действия сертификата уже истёк")
    if not _same_key(cert, key):
        raise TlsError("Сертификат не подходит к закрытому ключу")
    r = row(db)
    r.cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    r.chain_pem = "".join(
        c.public_bytes(serialization.Encoding.PEM).decode() for c in _chain(chain)
    )
    r.key_enc = security.encrypt(_key_pem(key))
    r.pending_key_enc = None
    r.subject = cert.subject.rfc4514_string()[:256]
    r.issuer = cert.issuer.rfc4514_string()[:256]
    r.sans = ", ".join(_san_list(cert))
    r.not_after = cert.not_valid_after_utc
    r.fingerprint = _fingerprint(cert)
    r.source = source


def _san_list(cert: x509.Certificate) -> list[str]:
    try:
        ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return []
    return [*ext.get_values_for_type(x509.DNSName),
            *[str(i) for i in ext.get_values_for_type(x509.IPAddress)]]  # fmt: skip


def selfsigned(db: Session, cn: str, sans: list[str], days: int) -> None:
    if not 1 <= days <= MAX_DAYS:
        raise TlsError(f"Срок: от 1 до {MAX_DAYS} суток")
    names = parse_sans([cn, *sans])
    key = _new_key()
    name = _name(cn)
    now = clock.utcnow()
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    _store(db, cert, key, "", "selfsigned")


def csr(db: Session, cn: str, sans: list[str], org: str = "") -> str:
    names = parse_sans([cn, *sans])
    key = _new_key()
    req = (
        x509.CertificateSigningRequestBuilder()
        .subject_name(_name(cn, org))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    row(db).pending_key_enc = security.encrypt(_key_pem(key))
    return req.public_bytes(serialization.Encoding.PEM).decode()


def install_signed(db: Session, cert_pem: str, chain_pem: str = "") -> None:
    r = row(db)
    if not r.pending_key_enc:
        raise TlsError("Сначала создайте запрос на сертификат (CSR)")
    key = _load_key(security.decrypt(r.pending_key_enc))
    cert = _load_cert(cert_pem)
    # если в файл положили полную цепочку, лишнее уходит в цепочку
    extra = chain_pem
    _store(db, cert, key, extra, "csr")


def upload_pair(db: Session, cert_pem: str, key_pem: str, chain_pem: str = "") -> None:
    certs = _chain(cert_pem)
    if not certs:
        raise TlsError("Не удалось прочитать сертификат (нужен PEM)")
    leaf, rest = certs[0], certs[1:]
    chain = "".join(c.public_bytes(serialization.Encoding.PEM).decode() for c in rest) + (
        chain_pem or ""
    )
    _store(db, leaf, _load_key(key_pem), chain, "upload")


def remove(db: Session) -> None:
    r = row(db)
    if r.https_enabled:
        raise TlsError("Сначала выключите HTTPS")
    for f in ("cert_pem", "chain_pem", "key_enc", "pending_key_enc", "subject", "issuer",
              "sans", "not_after", "fingerprint", "source"):  # fmt: skip
        setattr(r, f, None)


def info(db: Session) -> dict[str, Any]:
    r = row(db)
    left = None
    if r.not_after is not None:
        left = (r.not_after - clock.utcnow()).days
    return {
        "has_cert": bool(r.cert_pem), "subject": r.subject, "issuer": r.issuer,
        "sans": [s for s in (r.sans or "").split(", ") if s],
        "not_after": r.not_after.isoformat() if r.not_after else None, "days_left": left,
        "fingerprint": r.fingerprint, "source": r.source, "https_enabled": r.https_enabled,
        "pending_csr": bool(r.pending_key_enc), "self_signed": r.source == "selfsigned",
        "expired": left is not None and left < 0,
    }  # fmt: skip


def set_enabled(db: Session, enabled: bool) -> bool:
    """Включить/выключить HTTPS в базе; возвращает прежнее значение."""
    r = row(db)
    if enabled and not r.cert_pem:
        raise TlsError("Сначала создайте или загрузите сертификат")
    old = bool(r.https_enabled)
    r.https_enabled = enabled
    if enabled:
        from nodus.models import Setting

        cookie = db.scalar(select(Setting).where(Setting.key == "auth.cookie_secure"))
        if cookie is not None:
            cookie.value = True
    return old


def materialize(db: Session, directory: Path | None = None) -> bool:
    """Записать файлы сертификата и uvicorn.env. Запускается от root (nodus-cli tls-sync).
    Без сертификата файлы удаляются и HTTPS не включается."""
    d = directory or tls_dir()
    r = row(db)
    d.mkdir(parents=True, exist_ok=True)
    cert, key, envf = d / "cert.pem", d / "key.pem", d / "uvicorn.env"
    from nodus.web_ports import portal_port

    port_env = f"NODUS_PORT={portal_port(db)}\n"
    if not (r.cert_pem and r.key_enc):
        for f in (cert, key):
            f.unlink(missing_ok=True)
        _write(envf, port_env + "NODUS_SSL_ARGS=\n", 0o644)
        return False
    _write(cert, r.cert_pem + (r.chain_pem or ""), 0o644)
    _write(key, security.decrypt(r.key_enc), 0o640)
    try:
        import grp

        os.chown(key, 0, grp.getgrnam("nodus").gr_gid)
    except (KeyError, PermissionError, ImportError):
        pass
    args = f"--ssl-keyfile {key} --ssl-certfile {cert}" if r.https_enabled else ""
    _write(envf, port_env + f"NODUS_SSL_ARGS={args}\n", 0o644)
    return True


def _write(path: Path, text: str, mode: int) -> None:
    tmp = path.with_name(path.name + ".new")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def check_expiry(db: Session) -> None:
    """События «сертификат скоро истечёт / истёк» (вызывается периодически главным узлом)."""
    from nodus import events_service

    r = row(db)
    if r.not_after is None:
        events_service.resolve(db, "tls_expiring")
        return
    left = (r.not_after - clock.utcnow()).days
    det = {"not_after": r.not_after.isoformat()}
    if left < 0:
        events_service.emit(
            db, "tls", "tls_expiring", "Срок действия сертификата станции истёк",
            level="error", details=det,
            recovery_managed=True,
        )  # fmt: skip
    elif left < WARN_DAYS:
        events_service.emit(
            db, "tls", "tls_expiring", f"Сертификат станции истекает через {left} дн.",
            level="warning", details=det,
            recovery_managed=True,
        )  # fmt: skip
    else:
        events_service.resolve(db, "tls_expiring")
