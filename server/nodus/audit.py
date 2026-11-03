from typing import Any

from sqlalchemy.orm import Session

from nodus.models import AuditLog


def write_audit(
    db: Session,
    action: str,
    *,
    user_id: int | None = None,
    object_type: str | None = None,
    object_id: int | str | None = None,
    details: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    """Запись в журнал действий. Коммит делает вызывающий."""
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            object_type=object_type,
            object_id=None if object_id is None else str(object_id),
            details=details,
            ip_address=ip,
        )
    )
