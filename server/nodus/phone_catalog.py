"""Справочник моделей телефонов: линии, клавиши, модули расширения.

Данные из руководств Grandstream (Administration Guide GRP261x/262x/263x/2670/2650 и Extension
Modules FAQ). Там, где в источниках расхождение, поле помечено в `note`, а значение не
выдумывается: `None` означает «не подтверждено, проверить на аппарате».
Справочник нужен будущему редактору клавиш: сколько клавиш у телефона и можно ли добавить модуль.
"""

from __future__ import annotations

from typing import Any

MAX_MODULES = 4  # модулей расширения на телефон (GBX20 и GXP2200EXT)
KEYS_PER_MODULE = 40  # у обоих модулей 2 столбца по 20 клавиш

BLF_TYPES = ("blf", "line", "speed_dial", "park", "transfer", "none")  # виды клавиши, план

CATALOG: list[dict[str, Any]] = [
    {
        "model": "J6",
        "vendor": "Fanvil",
        "accounts": 20,
        "line_keys": 9,
        "blf_keys": 18,
        "expansion": {"module": "EXT (3 страницы)", "max_modules": 1, "keys_per_module": 60},
        "note": "Модель указана владельцем; веб 2.12.22.2. Аппарат 2×9, EXT 3×20. "
        "Проверена одна подключённая панель; больший состав не подтверждён.",
    },
    {
        "model": "GRP2613",
        "vendor": "Grandstream",
        "accounts": 4,
        "line_keys": 6,
        "blf_keys": 24,
        "expansion": None,
        "note": "Модули расширения не поддерживаются. На старых версиях железа линий 3.",
    },
    {
        "model": "GRP2615",
        "vendor": "Grandstream",
        "accounts": 16,
        "line_keys": 10,
        "blf_keys": 40,
        "expansion": {"module": "GBX20", "max_modules": 4, "keys_per_module": 40},
        "note": "",
    },
    {
        "model": "GRP2624",
        "vendor": "Grandstream",
        "accounts": 12,
        "line_keys": 8,
        "blf_keys": 32,
        "expansion": {"module": "GBX20", "max_modules": 4, "keys_per_module": 40},
        "note": "В руководстве противоречие: FAQ перечисляет GRP2624 среди совместимых с GBX20, "
        "администраторское руководство говорит «нет». Проверить на аппарате.",
    },
    {
        "model": "GRP2636",
        "vendor": "Grandstream",
        "accounts": 16,
        "line_keys": None,
        "blf_keys": 24,
        "expansion": None,
        "note": "Число линейных клавиш в руководстве указано по-разному (12 и 24). Модуль "
        "расширения: руководство говорит «да», FAQ GBX20 для этой модели не перечисляет. "
        "Проверить на аппарате.",
    },
    {
        "model": "GRP2650",
        "vendor": "Grandstream",
        "accounts": 16,
        "line_keys": 14,
        "blf_keys": 56,
        "expansion": {"module": "GBX20", "max_modules": 4, "keys_per_module": 40},
        "note": "56 виртуальных клавиш (VPK).",
    },
    {
        "model": "GRP2670",
        "vendor": "Grandstream",
        "accounts": 16,
        "line_keys": 14,
        "blf_keys": None,
        "expansion": {"module": "GBX20", "max_modules": 4, "keys_per_module": 40},
        "note": "",
    },
    {
        "model": "GXP2140",
        "vendor": "Grandstream",
        "accounts": None,
        "line_keys": None,
        "blf_keys": None,
        "expansion": {"module": "GXP2200EXT", "max_modules": 4, "keys_per_module": 40},
        "note": "Свои клавиши модели не сверены.",
    },
    {
        "model": "GXP2170",
        "vendor": "Grandstream",
        "accounts": None,
        "line_keys": None,
        "blf_keys": None,
        "expansion": {"module": "GXP2200EXT", "max_modules": 4, "keys_per_module": 40},
        "note": "Свои клавиши модели не сверены.",
    },
]


def find(model: str) -> dict[str, Any] | None:
    m = model.strip().upper()
    return next((c for c in CATALOG if c["model"].upper() == m), None)


def total_keys(entry: dict[str, Any], modules: int = 0) -> int | None:
    """Сколько клавиш всего с учётом числа модулей; None, если у модели число неизвестно."""
    own = entry.get("blf_keys")
    if own is None:
        return None
    exp = entry.get("expansion")
    if modules and not exp:
        return own
    per = exp["keys_per_module"] if exp else 0
    return own + per * min(modules, exp["max_modules"] if exp else 0)


def zone_of(position: int, own_keys: int) -> int:
    """Где клавиша: 0 — на самом аппарате, 1.. — номер модуля расширения (EXT)."""
    if position <= own_keys:
        return 0
    return (position - own_keys - 1) // KEYS_PER_MODULE + 1


def zone_name(position: int, own_keys: int, model: Any = None) -> str:
    per = module_capacity(model)
    z = 0 if position <= own_keys else (position - own_keys - 1) // per + 1
    return "phone" if z == 0 else f"ext{z}"


DEFAULT_LAYOUT = {"phone_page_size": 0, "module_page_size": 40, "module_pages": 1, "max_modules": 4}


def key_layout(model: Any) -> dict[str, int]:
    return {**DEFAULT_LAYOUT, **(getattr(model, "key_layout", None) or {})}


def module_capacity(model: Any) -> int:
    layout = key_layout(model)
    return layout["module_page_size"] * layout["module_pages"]


def key_limit(model: Any, modules: int) -> int:
    return (model.key_count if model else 0) + module_capacity(model) * modules
