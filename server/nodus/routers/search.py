"""Общий поиск без секретов; разделы выдачи ограничены правами текущего пользователя."""

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from nodus.deps import get_db, resolve
from nodus.models import Device, DirectoryEntry, Extension, PhoneModel

router = APIRouter(prefix="/api", tags=["search"])


@router.get("/search")
def search(
    request: Request, q: str = Query("", max_length=100), db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    _, perms = resolve(request, db)
    term = q.strip()
    if not term:
        return []
    like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    out = []
    if "devices.edit" in perms:
        mac = term.lower().replace(":", "").replace("-", "").replace(".", "")
        maclike = "%" + mac.replace("%", "\\%").replace("_", "\\_").replace("\\", "\\\\") + "%"
        stmt = (
            select(Device, Extension, PhoneModel)
            .join(PhoneModel, Device.model_id == PhoneModel.id)
            .outerjoin(Extension, Device.extension_id == Extension.id)
            .where(
                Device.is_deleted.is_(False),
                or_(
                    Device.mac.ilike(maclike, escape="\\"),
                    Device.last_ip.ilike(like, escape="\\"),
                    Device.note.ilike(like, escape="\\"),
                    Extension.number.ilike(like, escape="\\"),
                    Extension.name.ilike(like, escape="\\"),
                    PhoneModel.name.ilike(like, escape="\\"),
                ),
            )
            .order_by(Device.mac)
            .limit(20)
        )
        for d, e, model in db.execute(stmt):
            out.append(
                {
                    "kind": "device",
                    "id": d.id,
                    "title": e.name if e else model.name,
                    "detail": " · ".join(
                        filter(None, [e.number if e else None, d.mac, d.last_ip, model.name])
                    ),
                    "href": f"#/devices?device={d.id}",
                }
            )
    if "extensions.edit" in perms:
        for e in db.scalars(
            select(Extension)
            .where(
                Extension.is_deleted.is_(False),
                or_(
                    Extension.number.ilike(like, escape="\\"),
                    Extension.name.ilike(like, escape="\\"),
                ),
            )
            .order_by(Extension.number)
            .limit(15)
        ):
            out.append(
                {
                    "kind": "extension",
                    "id": e.id,
                    "title": e.name,
                    "detail": e.number,
                    "href": f"#/extensions?q={quote(e.number)}",
                }
            )
        for e in db.scalars(
            select(DirectoryEntry)
            .where(
                DirectoryEntry.is_deleted.is_(False),
                DirectoryEntry.status == "active",
                or_(
                    DirectoryEntry.full_name.ilike(like, escape="\\"),
                    DirectoryEntry.department.ilike(like, escape="\\"),
                    DirectoryEntry.mobile.ilike(like, escape="\\"),
                ),
            )
            .order_by(DirectoryEntry.full_name)
            .limit(15)
        ):
            out.append(
                {
                    "kind": "employee",
                    "id": e.id,
                    "title": e.full_name,
                    "detail": e.department,
                    "href": f"#/directory?q={quote(e.full_name)}",
                }
            )
    return out
