"""Сертификаты станции: самоподписанный, запрос в УЦ, загрузка своего; включение HTTPS портала."""

from __future__ import annotations

import socket
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from nodus import apply_service as ap
from nodus import tls_service as tls
from nodus import wizard_service
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Setting

router = APIRouter(prefix="/api/tls", tags=["tls"])
manage = require_permission("nodes.manage")


class NameIn(BaseModel):
    cn: str = Field(min_length=1, max_length=253)
    sans: list[str] = Field(default_factory=list, max_length=30)


class SelfSignedIn(NameIn):
    days: int = 825


class CsrIn(NameIn):
    org: str = ""


class SignedIn(BaseModel):
    cert_pem: str = Field(max_length=100_000)
    chain_pem: str = Field(default="", max_length=100_000)


class UploadIn(SignedIn):
    key_pem: str = Field(max_length=100_000)


def _wrap(fn: Any) -> Any:
    try:
        return fn()
    except tls.TlsError as e:
        raise HTTPException(422, str(e)) from e


def _audit(ctx: Ctx, action: str, **details: Any) -> None:
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type="tls", details=details, ip=ctx.ip)


@router.get("")
def state(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    from nodus import web_ports

    ifs = wizard_service.interfaces()
    return {
        **tls.info(ctx.db),
        "helper": ap.helper_installed(),
        "job": ap.job(),
        "suggest": {"cn": socket.gethostname(), "sans": sorted({i["address"] for i in ifs})},
        "cookie_secure": _cookie_secure(ctx),
        "portal_port": web_ports.portal_port(ctx.db),
        "provisioning_http_port": web_ports.provisioning_port(ctx.db),
    }


def _cookie_secure(ctx: Ctx) -> bool:
    row = ctx.db.scalar(select(Setting).where(Setting.key == "auth.cookie_secure"))
    return bool(row.value) if row else False


@router.post("/selfsigned")
def selfsigned(body: SelfSignedIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _wrap(lambda: tls.selfsigned(ctx.db, body.cn, body.sans, body.days))
    _audit(ctx, "tls_selfsigned_created", cn=body.cn, days=body.days)
    ctx.db.commit()
    return tls.info(ctx.db)


@router.post("/csr")
def csr(body: CsrIn, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    pem = _wrap(lambda: tls.csr(ctx.db, body.cn, body.sans, body.org.strip()))
    _audit(ctx, "tls_csr_created", cn=body.cn)
    ctx.db.commit()
    return {"csr": pem}


@router.post("/signed")
def signed(body: SignedIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _wrap(lambda: tls.install_signed(ctx.db, body.cert_pem, body.chain_pem))
    _audit(ctx, "tls_signed_installed")
    ctx.db.commit()
    return tls.info(ctx.db)


@router.post("/upload")
def upload(body: UploadIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _wrap(lambda: tls.upload_pair(ctx.db, body.cert_pem, body.key_pem, body.chain_pem))
    _audit(ctx, "tls_uploaded")
    ctx.db.commit()
    return tls.info(ctx.db)


@router.delete("")
def delete(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _wrap(lambda: tls.remove(ctx.db))
    _audit(ctx, "tls_removed")
    ctx.db.commit()
    return tls.info(ctx.db)


def _apply(ctx: Ctx, enable: bool) -> dict[str, Any]:
    try:
        ap.submit("tls-apply", enable=enable)
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    _audit(ctx, "tls_apply_started", enable=enable)
    ctx.db.commit()
    return ap.job()


@router.post("/enable", status_code=202)
def enable(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Включить HTTPS (или применить заменённый сертификат): портал перезапустится."""
    if not tls.row(ctx.db).cert_pem:
        raise HTTPException(409, "Сначала создайте или загрузите сертификат")
    if tls.info(ctx.db)["expired"]:
        raise HTTPException(422, "Срок действия сертификата истёк")
    return _apply(ctx, True)


@router.post("/disable", status_code=202)
def disable(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Выключить HTTPS; «cookie только по HTTPS» выключается тоже, иначе вход по http не пройдёт."""
    row = ctx.db.scalar(select(Setting).where(Setting.key == "auth.cookie_secure"))
    if row is not None and row.value:
        row.value = False
        _audit(ctx, "setting_changed", key="auth.cookie_secure", old=True, new=False)
    return _apply(ctx, False)
