"""Наследование параметров аппарата: модель → профиль → личные исключения."""

from typing import Any

from sqlalchemy.orm import Session

from nodus.models.phones import Device, PhoneModel, PhoneProfile


def validate_overrides(raw: dict[str, Any]) -> dict[str, Any]:
    from nodus import provisioning as pv

    if set(raw) - set(pv.PARAM_DEFAULTS):
        raise ValueError("В профиле и исключениях допустимы только параметры телефона, без паролей")
    checked = pv.validate_params(raw)
    return {k: checked[k] for k in raw}


def effective_params(db: Session, device: Device, model: PhoneModel) -> dict[str, Any]:
    from nodus import provisioning as pv

    profile = db.get(PhoneProfile, device.profile_id) if device.profile_id else None
    return {
        **pv.PARAM_DEFAULTS,
        **(model.params or {}),
        **(profile.params if profile else {}),
        **(device.params or {}),
    }


def key_template(db: Session, device: Device) -> int | None:
    profile = db.get(PhoneProfile, device.profile_id) if device.profile_id else None
    return device.key_template_id or (profile.key_template_id if profile else None)
