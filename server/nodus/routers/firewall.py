"""Сетевая защита: сети, правила служб, подсказки сетей, применение с автооткатом."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from nodus import apply_service as ap
from nodus import firewall_service as fw
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Setting
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/firewall", tags=["firewall"])
manage = require_permission("nodes.manage")


class NetIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    cidr: str = Field(min_length=3, max_length=64)


class ServicesIn(BaseModel):
    services: dict[str, dict[str, Any]]


def _guard(fn: Any, *a: Any) -> Any:
    try:
        return fn(*a)
    except fw.FwError as e:
        raise HTTPException(e.status, str(e)) from e


def _submit(action: str) -> None:
    try:
        ap.submit(action)
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e


def _nets(ctx: Ctx) -> list[dict[str, Any]]:
    return [{"id": n.id, "name": n.name, "cidr": n.cidr} for n in fw.nets(ctx.db)]


@router.get("")
def state(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    st = fw.helper_state()
    return {
        "enabled": bool(get_setting(ctx.db, "firewall.enabled")),
        "nft": fw.nft_present(),
        "helper": ap.helper_installed(),
        "change": {k: v for k, v in st.items() if k not in ("old", "new")},
        "job": ap.job(),
        "nets": _nets(ctx),
        "services": [
            {
                "key": k,
                "title": fw.SERVICE_TITLES[k],
                "mode": v["mode"],
                "nets": v["nets"],
                "ports": ", ".join(f"{p.upper()} {n}" for p, n in fw.catalog(ctx.db)[k]),
            }
            for k, v in fw.get_services(ctx.db).items()
        ],  # fmt: skip
        "admin_ip": ctx.ip,
        "last": get_setting(ctx.db, "firewall.last_applied"),
    }


@router.get("/change")
def change(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Лёгкий запрос для полосы подтверждения."""
    st = fw.helper_state()
    return {"change": {k: v for k, v in st.items() if k not in ("old", "new")},
            "job": ap.job()}  # fmt: skip


@router.get("/suggestions")
def suggestions(ctx: Ctx = Depends(manage)) -> list[dict[str, str]]:
    return fw.suggestions(ctx.db, ctx.ip)


@router.post("/nets", status_code=201)
def add_net(body: NetIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    row = _guard(fw.add_net, ctx.db, body.name, body.cidr)
    write_audit(ctx.db, "firewall_net_added", user_id=ctx.user.id, object_type="firewall",
                object_id=row.id, ip=ctx.ip,
                details={"name": row.name, "cidr": row.cidr})  # fmt: skip
    ctx.db.commit()
    return {"id": row.id, "name": row.name, "cidr": row.cidr}


@router.delete("/nets/{net_id}")
def remove_net(net_id: int, ctx: Ctx = Depends(manage)) -> dict[str, str]:
    name = _guard(fw.remove_net, ctx.db, net_id)
    write_audit(ctx.db, "firewall_net_removed", user_id=ctx.user.id, object_type="firewall",
                object_id=net_id, details={"name": name}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "deleted"}


@router.put("/services")
def set_services(body: ServicesIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    services = _guard(fw.validate_services, ctx.db, body.services)
    fw.set_services(ctx.db, services)
    write_audit(ctx.db, "firewall_services_changed", user_id=ctx.user.id, object_type="firewall",
                object_id=None, details=services, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"status": "ok"}


@router.post("/auto")
def auto(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    res = fw.auto_setup(ctx.db, ctx.ip)
    write_audit(ctx.db, "firewall_auto_setup", user_id=ctx.user.id, object_type="firewall",
                object_id=None, details=res, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return res


@router.post("/preview")
def preview(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    res = fw.compute(ctx.db, ctx.ip)
    return {k: v for k, v in res.items() if k != "ruleset"}


@router.post("/apply", status_code=202)
def apply_rules(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if not fw.nft_present():
        raise HTTPException(409, "На станции не установлен nftables: поставьте пакет nftables")
    if fw.helper_state().get("state") == "pending":
        raise HTTPException(409, "Предыдущие правила ещё не подтверждены")
    res = fw.compute(ctx.db, ctx.ip)
    if res["errors"]:
        raise HTTPException(422, " ".join(res["errors"]))
    wait = int(get_setting(ctx.db, "firewall.confirm_seconds"))
    fw.write_params(res["ruleset"], wait)
    _submit("fw-apply")
    write_audit(ctx.db, "firewall_apply_started", user_id=ctx.user.id, object_type="firewall",
                object_id=None, details={"warnings": res["warnings"]}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/confirm", status_code=202)
def confirm(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if fw.helper_state().get("state") != "pending":
        raise HTTPException(409, "Нет правил, ожидающих подтверждения")
    _submit("fw-confirm")
    row = ctx.db.scalar(select(Setting).where(Setting.key == "firewall.enabled"))
    if row is not None:
        row.value = True
    write_audit(ctx.db, "firewall_confirmed", user_id=ctx.user.id, object_type="firewall",
                object_id=None, details=None, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/revert", status_code=202)
def revert(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if fw.helper_state().get("state") != "pending":
        raise HTTPException(409, "Нет правил для отмены")
    _submit("fw-revert")
    write_audit(ctx.db, "firewall_reverted", user_id=ctx.user.id, object_type="firewall",
                object_id=None, details=None, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/disable", status_code=202)
def disable(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _submit("fw-disable")
    row = ctx.db.scalar(select(Setting).where(Setting.key == "firewall.enabled"))
    if row is not None:
        row.value = False
    write_audit(ctx.db, "firewall_disabled", user_id=ctx.user.id, object_type="firewall",
                object_id=None, details=None, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()
