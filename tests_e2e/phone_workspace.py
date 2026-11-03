"""Браузерная регрессия мастера, профилей, назначения, замены и общего поиска.
Запуск: NODUS_E2E_CASE=phones make e2e. Нужна отдельная тестовая БД.
"""

import os
from pathlib import Path

import pyotp
from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("NODUS_E2E_BASE", "http://localhost:8765")
ROOT = Path(__file__).parent / "out" / "phones"
ROOT.mkdir(parents=True, exist_ok=True)
NUMBER = "1002"
PROFILE_NAME = "Офис-e2e"
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.environ.get("NODUS_CHROMIUM") or None
    )
    context = browser.new_context(
        base_url=BASE, viewport={"width": 1440, "height": 1000}
    )

    def api(method, path, json=None, headers=None):
        r = context.request.fetch(
            BASE + path, method=method, data=json, headers=headers
        )
        assert r.ok, (method, path, r.status, r.text()[:200])
        return r.json() if r.body() else None

    api(
        "POST",
        "/api/setup/finish",
        json={"login": "phone-e2e", "password": "Quartz-Orchid-Test-42"},
        headers={"X-Setup-Token": os.environ["NODUS_E2E_SETUP_CODE"]},
    )
    api(
        "POST",
        "/api/auth/login",
        json={"login": "phone-e2e", "password": "Quartz-Orchid-Test-42"},
    )
    secret = api("POST", "/api/auth/totp/enroll")["secret"]
    api("POST", "/api/auth/totp/confirm", json={"code": pyotp.TOTP(secret).now()})
    api("POST", "/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    e = api("POST", "/api/extensions", json={"number": "1001", "name": "Петров"})
    m = api(
        "POST",
        "/api/phone-models",
        json={
            "name": "Тестовая модель",
            "key_count": 4,
            "template_body": "user={{ number }}\nlang={{ language }}\npass={{ sip_password }}",
        },
    )
    api(
        "POST",
        "/api/devices",
        json={"mac": "001565aa0001", "model_id": m["id"], "extension_id": e["id"]},
    )
    api(
        "POST",
        "/api/directory",
        json={"full_name": "Петров", "number": "1001", "department": "Офис"},
    )
    api(
        "PUT",
        "/api/settings",
        json={
            "values": {
                "provisioning.sip_server": "192.0.2.10",
                "provisioning.base_url": "http://192.0.2.10:8765",
            }
        },
    )
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(BASE + "/#/phoneprofiles")
    page.get_by_role("button", name="Добавить профиль", exact=True).click()
    dialog = page.locator("dialog[open]").last
    dialog.get_by_label("Название", exact=True).fill(PROFILE_NAME)
    language = dialog.locator(".setting-line").filter(has_text="Язык (две буквы)")
    language.get_by_role("checkbox").check()
    language.locator('input[aria-label="Язык (две буквы)"]').fill("en")
    dialog.get_by_role("button", name="Сохранить", exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(page.locator("tr").filter(has_text=PROFILE_NAME)).to_be_visible()
    print("PASS: browser profile creation", flush=True)
    page.goto(BASE + "/#/devices")
    page.get_by_role("button", name="Подключить телефон", exact=True).click()
    dialog = page.locator("dialog[open]").last
    dialog.get_by_label("MAC", exact=True).fill("001565aa0002")
    dialog.get_by_role("combobox", name="Модель", exact=True).select_option(
        str(m["id"])
    )
    dialog.get_by_role("button", name="Далее", exact=True).click()
    dialog.get_by_role("checkbox", name="Новый номер", exact=True).check()
    dialog.get_by_label("Номер", exact=True).fill(NUMBER)
    dialog.get_by_label("Имя", exact=True).fill("Мастер")
    profile = next(
        x
        for x in api("GET", "/api/phone-workspace/profiles")
        if x["name"] == PROFILE_NAME
    )
    dialog.get_by_role("combobox", name="Профиль", exact=True).select_option(
        str(profile["id"])
    )
    dialog.get_by_role("button", name="Далее", exact=True).click()
    dialog.get_by_role("button", name="Подключить телефон", exact=True).click()
    card = page.locator("dialog[open]").last
    expect(
        card.get_by_role("heading", name=f"Телефон {NUMBER}", exact=True)
    ).to_be_visible()
    expect(card).to_contain_text("Почему не работает?")
    expect(card).to_contain_text("Регистрации нет")
    page.screenshot(path=str(ROOT / "phone-card.png"), full_page=True)
    card.get_by_role("button", name="Закрыть", exact=True).click()
    print(
        "PASS: wizard creates number/device/profile; unified card shows diagnostics",
        flush=True,
    )
    page.get_by_role("button", name="Массовое назначение", exact=True).click()
    dialog = page.locator("dialog[open]").last
    dialog.get_by_label("CSV", exact=True).fill(
        f"MAC;Модель;Номер;Сотрудник;Профиль\n001565aa0003;Тестовая модель;1001;Петров;{PROFILE_NAME}"
    )
    dialog.get_by_role("button", name="Разобрать CSV", exact=True).click()
    expect(dialog.get_by_label("MAC строки 1", exact=True)).to_have_value(
        "001565aa0003"
    )
    dialog.get_by_role("button", name="Предпросмотр", exact=True).click()
    expect(dialog.get_by_role("heading", name="Предпросмотр")).to_be_visible()
    dialog.get_by_role("button", name="Применить назначения", exact=True).click()
    expect(dialog).not_to_be_visible()
    print("PASS: CSV -> editable batch -> preview -> atomic assignment", flush=True)
    row = page.locator("tr").filter(has_text="00:15:65:AA:00:02")
    row.get_by_role("button", name="Карточка", exact=True).click()
    card = page.locator("dialog[open]").last
    card.get_by_role("button", name="Заменить аппарат", exact=True).click()
    replacement = page.locator("dialog").filter(
        has=page.get_by_role("heading", name="Замена телефона", exact=True)
    )
    replacement.get_by_label("Новый MAC", exact=True).fill("001565aa0004")
    replacement.get_by_role("button", name="Проверить замену", exact=True).click()
    expect(replacement).to_contain_text("00:15:65:AA:00:04")
    replacement.get_by_role("button", name="Заменить аппарат", exact=True).click()
    expect(replacement).not_to_be_visible()
    card = page.locator("dialog[open]").last
    expect(card).to_contain_text("00:15:65:AA:00:04")
    card.get_by_role("button", name="Закрыть", exact=True).click()
    devices = api("GET", "/api/devices")
    new = next(d for d in devices if d["mac"] == "00:15:65:AA:00:04")
    assert new["number"] == NUMBER and new["profile_id"] == profile["id"]
    assert not any(d["mac"] == "00:15:65:AA:00:02" for d in devices)
    page.get_by_role("searchbox", name="Поиск по станции", exact=True).fill(
        "00:15:65:AA:00:04"
    )
    page.locator(".global-search").get_by_role(
        "button", name="Найти", exact=True
    ).click()
    link = page.locator(f'.global-search a[href="#/devices?device={new["id"]}"]')
    expect(link).to_be_visible()
    link.click()
    expect(page.locator("dialog[open]").last).to_contain_text("00:15:65:AA:00:04")
    print(
        "PASS: replacement preserves number/profile; global search opens exact device card",
        flush=True,
    )
    assert not errors, errors
    browser.close()


print("OK: браузерные сценарии телефонов пройдены")
