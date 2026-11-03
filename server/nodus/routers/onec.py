"""Справочник из 1С: пароль, проверка, предпросмотр, обновление, загрузка файла CSV."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from nodus import clock, secrets_store
from nodus import ldap_service as ls
from nodus import onec_service as oc
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Setting

router = APIRouter(prefix="/api/onec", tags=["onec"])
manage = require_permission("settings.edit")


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class FileIn(BaseModel):
    csv: str = Field(max_length=5_000_000)
    apply: bool = False


def _guard(fn: Any, *a: Any) -> Any:
    try:
        return fn(*a)
    except ls.LdapError as e:
        raise HTTPException(e.status, str(e)) from e


def _remember(ctx: Ctx, res: dict[str, Any], via: str) -> None:
    setting = ctx.db.scalar(select(Setting).where(Setting.key == "onec.last_sync"))
    if setting is not None:
        setting.value = {**res, "at": clock.utcnow().isoformat(), "via": via}
    write_audit(ctx.db, "onec_imported", user_id=ctx.user.id, object_type="onec",
                object_id=None, details=res, ip=ctx.ip)  # fmt: skip


@router.get("/status")
def status(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    row = ctx.db.scalar(select(Setting).where(Setting.key == "onec.last_sync"))
    return {"has_password": oc.has_password(ctx.db), "last_sync": row.value if row else {}}


@router.put("/password")
def set_password(body: PasswordIn, ctx: Ctx = Depends(manage)) -> dict[str, bool]:
    secrets_store.put(ctx.db, oc.SECRET_KEY, body.password, ctx.user.id)
    write_audit(ctx.db, "onec_password_set", user_id=ctx.user.id, object_type="onec",
                object_id=None, details=None, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"has_password": True}


@router.post("/test")
def test(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    return oc.check(ctx.db)


@router.post("/preview")
def preview(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    return ls.plan(ctx.db, _guard(oc.fetch, ctx.db), "onec")  # type: ignore[no-any-return]


@router.post("/import")
def do_import(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    res = ls.apply(ctx.db, _guard(oc.fetch, ctx.db), ctx.user.id, "onec")
    _remember(ctx, res, "odata")
    ctx.db.commit()
    return res


@router.post("/file")
def from_file(body: FileIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Файл CSV, выгруженный из 1С; без apply — только предпросмотр."""
    rows = _guard(oc.parse_csv, body.csv)
    if not body.apply:
        return ls.plan(ctx.db, rows, "onec")  # type: ignore[no-any-return]
    res = ls.apply(ctx.db, rows, ctx.user.id, "onec")
    _remember(ctx, res, "file")
    ctx.db.commit()
    return res
