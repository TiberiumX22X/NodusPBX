"""Справочник из каталога LDAP / Active Directory: пароль, проверка, предпросмотр, обновление."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from nodus import clock, secrets_store
from nodus import ldap_service as ls
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.models import Setting

router = APIRouter(prefix="/api/ldap", tags=["ldap"])
manage = require_permission("settings.edit")


class PasswordIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


def _guard(fn: Any, *a: Any) -> Any:
    try:
        return fn(*a)
    except ls.LdapError as e:
        raise HTTPException(e.status, str(e)) from e


@router.get("/status")
def status(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    row = ctx.db.scalar(select(Setting).where(Setting.key == "ldap.last_sync"))
    return {"has_password": ls.has_password(ctx.db), "last_sync": row.value if row else {}}


@router.put("/password")
def set_password(body: PasswordIn, ctx: Ctx = Depends(manage)) -> dict[str, bool]:
    secrets_store.put(ctx.db, ls.SECRET_KEY, body.password, ctx.user.id)
    write_audit(ctx.db, "ldap_password_set", user_id=ctx.user.id, object_type="ldap",
                object_id=None, details=None, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return {"has_password": True}


@router.post("/test")
def test(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    return ls.check(ctx.db)


@router.post("/preview")
def preview(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    rows = _guard(ls.fetch, ctx.db)
    return ls.plan(ctx.db, rows)  # type: ignore[no-any-return]


@router.post("/import")
def do_import(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    rows = _guard(ls.fetch, ctx.db)
    res = ls.apply(ctx.db, rows, ctx.user.id)
    setting = ctx.db.scalar(select(Setting).where(Setting.key == "ldap.last_sync"))
    if setting is not None:
        setting.value = {**res, "at": clock.utcnow().isoformat()}
    write_audit(ctx.db, "ldap_imported", user_id=ctx.user.id, object_type="ldap",
                object_id=None, details=res, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return res
