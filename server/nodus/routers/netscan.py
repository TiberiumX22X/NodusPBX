"""Поиск телефонов в сети: запуск, ход и результат; добавление найденных идёт через /api/devices."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from nodus import netscan_service as ns
from nodus import os_service
from nodus import provisioning as pv
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Device, Extension, PhoneModel

router = APIRouter(prefix="/api", tags=["netscan"])
edit = require_permission("devices.edit")


def _suggest() -> str:
    """Подсеть по умолчанию — та, в которой станция сама: первая частная сеть интерфейса."""
    for it in os_service.interfaces():
        for a in it["addresses"]:
            if a["prefix"] >= 21 and a["address"].startswith(("10.", "172.", "192.168.")):
                return str(ns.parse_cidr(f"{a['address']}/{a['prefix']}"))
    return ""


def _match_model(models: list[PhoneModel], name: str) -> int | None:
    n = name.lower()
    if not n:
        return None
    for m in models:
        if m.name.lower() == n:
            return m.id
    for m in models:
        if n in m.name.lower() or m.name.lower() in n:
            return m.id
    return None


class ScanIn(BaseModel):
    cidr: str


@router.get("/network-scan/suggest")
def suggest(ctx: Ctx = Depends(edit)) -> dict[str, str]:
    return {"cidr": _suggest()}


@router.post("/network-scan", status_code=202)
def start_scan(body: ScanIn, ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    try:
        job = ns.start(body.cidr)
    except ns.ScanError as e:
        raise HTTPException(409 if "уже идёт" in str(e) else 422, str(e)) from e
    write_audit(
        ctx.db, "network_scan_started", user_id=ctx.user.id, details={"cidr": job.cidr}, ip=ctx.ip
    )
    ctx.db.commit()
    return {"cidr": job.cidr, "total": job.total}


@router.get("/network-scan")
def scan_result(ctx: Ctx = Depends(edit)) -> dict[str, Any]:
    job = ns.current()
    if job is None:
        return {"state": "none", "rows": []}
    models = list(ctx.db.scalars(select(PhoneModel).order_by(PhoneModel.name)))
    devices = {d.mac: d for d in ctx.db.scalars(select(Device).where(Device.is_deleted.is_(False)))}
    exts = {e.id: e.number for e in ctx.db.scalars(select(Extension))}
    rows = []
    for r in ns.describe(job):
        d = devices.get(r["mac"]) if r["mac"] else None
        rows.append(
            {
                **r,
                "mac": pv.display_mac(r["mac"]) if r["mac"] else None,
                "registered": d is not None,
                "number": exts.get(d.extension_id) if d and d.extension_id else None,
                "model_id": _match_model(models, r["model"]),
            }
        )
    return {
        "state": job.state, "error": job.error, "cidr": job.cidr,
        "done": job.done, "total": job.total, "rows": rows,
    }  # fmt: skip
