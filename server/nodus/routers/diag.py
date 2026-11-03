"""Обслуживание, часть 2: службы и запросы Asterisk на чтение (право nodes.manage)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from nodus import apply_service as ap
from nodus import diag_service as ds
from nodus import logwatch, station
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.maintenance_service import MaintError

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])
manage = require_permission("nodes.manage")


class QueryIn(BaseModel):
    id: str
    arg: str = ""


@router.get("/services")
def services(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    st = station.ha_status()
    return {
        "services": ds.all_status(),
        "helper": ap.helper_installed(),
        "job": ap.job(),
        "ha_role": st.get("local") if st else None,
    }


@router.post("/services/{key}/restart", status_code=202)
def restart(key: str, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    meta = ds.UNITS.get(key)
    if meta is None:
        raise HTTPException(404, "Такой службы нет в списке")
    st = station.ha_status()
    if meta["work"] and st and st.get("local") == "standby":
        raise HTTPException(
            409, "Это резервный узел: рабочие службы на нём остановлены намеренно, "
                 "их запускает переключение")  # fmt: skip
    try:
        ap.submit("service-restart", unit=key)
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    write_audit(ctx.db, "service_restart_started", user_id=ctx.user.id, object_type="service",
                object_id=key, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


class RebootIn(BaseModel):
    confirm: bool = False


@router.post("/reboot", status_code=202)
def reboot(body: RebootIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if not body.confirm:
        raise HTTPException(422, "Нужно подтверждение перезагрузки")
    logwatch.expect_reboot(ctx.db)
    ctx.db.commit()
    try:
        ap.submit("reboot")
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    write_audit(ctx.db, "server_reboot_started", user_id=ctx.user.id, object_type="server",
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.get("/asterisk/queries")
def queries(ctx: Ctx = Depends(manage)) -> list[dict[str, Any]]:
    return ds.catalog()


@router.post("/asterisk/query")
def query(body: QueryIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        res = ds.run_query(body.id, body.arg)
    except MaintError as e:
        raise HTTPException(e.status, str(e)) from e
    write_audit(ctx.db, "asterisk_query", user_id=ctx.user.id, object_type="asterisk",
                details={"command": res["command"]}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return res
