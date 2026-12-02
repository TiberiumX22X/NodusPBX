"""Настройка телефонов: шаблоны, файлы конфигурации, справочник для аппаратов."""

from __future__ import annotations

import io
import ipaddress
import json
import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from jinja2 import StrictUndefined, TemplateError
from jinja2.sandbox import SandboxedEnvironment
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import csvsafe
from nodus.models import (
    Device,
    DeviceKey,
    DirectoryEntry,
    Extension,
    ExtensionSecret,
    KeyTemplateItem,
    PhoneModel,
)
from nodus.phone_catalog import key_layout, module_capacity
from nodus.phone_profiles import effective_params, key_template
from nodus.provisioning_fanvil import FANVIL_J6_EXAMPLE
from nodus.provisioning_grandstream import GRANDSTREAM_EXAMPLES
from nodus.security import decrypt, encrypt
from nodus.settings_store import get_setting

MAC_RE = re.compile(r"^[0-9a-f]{12}$")
FILE_PATTERN_RE = re.compile(r"^[A-Za-z0-9._{}-]{1,128}$")
FIRMWARE_RE = re.compile(r"\b\d+(?:\.\d+){2,4}\b")


# ---- параметры моделей и часовые пояса ---------------------------------------------------------


# (зона IANA, подпись, строка пояса для телефонов Grandstream: имя и смещение с обратным знаком)
def _load_timezones() -> list[tuple[str, str, str]]:
    """Список поясов один на портал и телефоны: timezones.json (его же читает интерфейс)."""
    rows = json.loads((Path(__file__).with_name("timezones.json")).read_text(encoding="utf-8"))
    out = []
    for r in rows:
        off = int(r["offset"])
        tag = "UTC" if off == 0 else f"UTC{off:+d}"
        out.append((r["id"], f"{r['city']} ({tag})", r["posix"]))
    return out


TIMEZONES: list[tuple[str, str, str]] = _load_timezones()
_TZ_POSIX = {z: p for z, _, p in TIMEZONES}

PARAM_DEFAULTS: dict[str, Any] = {
    "timezone": "Asia/Yekaterinburg",
    "language": "ru",
    "date_format": 2,
    "time_format": 1,
    "vlan_dhcp": 0,
    "vlan_manual": 1,
    "vlan_tag": 0,
    "vlan_priority": 0,
    "auto_answer": True,
    "bluetooth": False,
    "screensaver": False,
    "brightness": 100,
}


def posix_timezone(zone: str) -> str:
    """Строка пояса для аппарата; «auto» — пояс берёт сам телефон (из DHCP)."""
    return "auto" if zone == "auto" else _TZ_POSIX.get(zone, "auto")


def utc_offset(zone: str) -> str:
    """Смещение вида «+5» или «-3» (для Yealink и других); пусто при «auto»."""
    posix = posix_timezone(zone)
    m = re.search(r"(-?\d+)(?::(\d+))?$", posix)
    if posix == "auto" or not m:
        return ""
    hours = -int(m.group(1))
    return f"{hours:+d}" + (f":{m.group(2)}" if m.group(2) else "")


def _int(v: Any, lo: int, hi: int, title: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"{title}: число от {lo} до {hi}")
    return v


def _bool(v: Any, title: str) -> bool:
    if not isinstance(v, bool):
        raise ValueError(f"{title}: да или нет")
    return v


def validate_params(raw: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """Проверка параметров шаблона. Пароль администратора приходит открытым в `admin_password`
    (пусто — оставить прежний) и сохраняется только зашифрованным."""
    current = current or {}
    unknown = set(raw) - set(PARAM_DEFAULTS) - {"admin_password"}
    if unknown:
        raise ValueError(f"Неизвестные параметры: {', '.join(sorted(unknown))}")
    out = {k: current.get(k, v) for k, v in PARAM_DEFAULTS.items()}
    out.update({k: v for k, v in raw.items() if k in PARAM_DEFAULTS})
    if out["timezone"] != "auto" and out["timezone"] not in _TZ_POSIX:
        raise ValueError("Часовой пояс: выберите из списка")
    if not isinstance(out["language"], str) or not re.fullmatch(r"[a-z]{2}", out["language"]):
        raise ValueError("Язык: две латинские буквы, например ru")
    out["date_format"] = _int(out["date_format"], 0, 5, "Формат даты")
    out["time_format"] = _int(out["time_format"], 0, 1, "Формат времени")
    out["vlan_dhcp"] = _int(out["vlan_dhcp"], 0, 1, "VLAN по DHCP")
    out["vlan_manual"] = _int(out["vlan_manual"], 0, 1, "VLAN вручную")
    out["vlan_tag"] = _int(out["vlan_tag"], 0, 4094, "Метка VLAN")
    out["vlan_priority"] = _int(out["vlan_priority"], 0, 7, "Приоритет VLAN")
    out["brightness"] = _int(out["brightness"], 0, 100, "Яркость")
    for k, title in (("auto_answer", "Автоответ"), ("bluetooth", "Bluetooth"),
                     ("screensaver", "Заставка")):  # fmt: skip
        out[k] = _bool(out[k], title)
    pw = raw.get("admin_password")
    if pw:
        if not isinstance(pw, str) or not 4 <= len(pw) <= 64 or "<" in pw or ">" in pw:
            raise ValueError("Пароль администратора аппаратов: от 4 до 64 знаков, без < и >")
        out["admin_password_enc"] = encrypt(pw)
    elif current.get("admin_password_enc"):
        out["admin_password_enc"] = current["admin_password_enc"]
    return out


def public_params(params: dict[str, Any] | None) -> dict[str, Any]:
    """Параметры для показа в портале: без пароля, только признак, что он задан."""
    p = {**PARAM_DEFAULTS, **(params or {})}
    has = bool(p.pop("admin_password_enc", None))
    p["has_admin_password"] = has
    return p


FIRMWARE_FILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,254}$")


class ConfigError(Exception):
    """Конфигурацию собрать нельзя; сообщение показывается администратору."""


def normalize_mac(raw: str) -> str:
    mac = re.sub(r"[:.\-\s]", "", raw or "").lower()
    if not MAC_RE.match(mac):
        raise ValueError("MAC: 12 шестнадцатеричных знаков, например 00:15:65:AA:00:01")
    return mac


def display_mac(mac: str) -> str:
    return ":".join(mac[i : i + 2] for i in range(0, 12, 2)).upper()


def validate_file_pattern(pattern: str) -> str:
    if not FILE_PATTERN_RE.match(pattern) or ".." in pattern:
        raise ValueError("Имя файла: латиница, цифры, точка, дефис, подчёркивание и {mac}")
    if "{mac}" not in pattern and "{MAC}" not in pattern:
        raise ValueError("В имени файла должно быть {mac} (строчными) или {MAC} (заглавными)")
    rest = re.sub(r"\{(mac|MAC)\}", "", pattern)
    if "{" in rest or "}" in rest:
        raise ValueError("В имени файла допустимы только {mac} и {MAC}")
    return pattern


def file_name(model: PhoneModel, mac: str) -> str:
    return model.file_name_pattern.replace("{mac}", mac).replace("{MAC}", mac.upper())


def _env(content_type: str) -> SandboxedEnvironment:
    return SandboxedEnvironment(
        undefined=StrictUndefined,
        autoescape="xml" in content_type.lower(),
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )


def _one_line(v: Any) -> Any:
    """В текстовых файлах настройки (не XML) перевод строки внутри значения начал бы новую
    команду: «Шеф\\naccount.1.password = …». Поэтому переводы строк в значениях заменяются."""
    if isinstance(v, str):
        return v.replace("\r", " ").replace("\n", " ")
    if isinstance(v, list):
        return [_one_line(x) for x in v]
    if isinstance(v, dict):
        return {k: _one_line(x) for k, x in v.items()}
    return v


def render(body: str, content_type: str, ctx: dict[str, Any]) -> str:
    if "xml" not in content_type.lower():
        ctx = _one_line(ctx)
    try:
        return _env(content_type).from_string(body).render(**ctx)
    except TemplateError as e:
        raise ConfigError(f"Ошибка шаблона: {e}") from e
    except Exception as e:  # noqa: BLE001  (шаблон исполняется в песочнице, любая ошибка — в сообщение)
        raise ConfigError(f"Ошибка шаблона: {e}") from e


def sample_context(key_count: int, layout: dict | None = None) -> dict[str, Any]:
    keys = [
        {"n": i, "number": f"10{i:02d}", "label": f"Кнопка {i}", "mode": "blf"}
        for i in range(1, key_count + 1)
    ]
    sample_secret = "*" * 8
    return _context(
        mac="001565aa0001",
        model="Пример",
        number="1001",
        display_name="Иванов А. П.",
        sip_password=sample_secret,
        number2="1002",
        display_name2="Иванов А. П. (2)",
        sip_password2=sample_secret,
        sip_server="pbx.example",
        sip_port=5060,
        ntp_server="ntp.example",
        directory_url="http://pbx.example:8080/prov/directory.xml",
        phonebook_url="pbx.example:8080/prov/phonebook.xml",
        config_server="pbx.example:8080/prov",
        firmware_server="pbx.example:8080/prov/firmware",
        firmware_file="fw.bin",
        timezone="Asia/Yekaterinburg",
        srtp="off",
        tls="off",
        keys=keys,
        module_keys=[],
        key_layout=layout or {},
        modules=1,
        params=dict(PARAM_DEFAULTS),
        admin_password=sample_secret,
    )


def _context(**kw: Any) -> dict[str, Any]:
    kw["MAC"] = kw["mac"].upper()
    kw["transport"] = "tls" if kw.get("tls") == "required" else "udp"
    kw["key_count"] = len(kw["keys"])
    p = {**PARAM_DEFAULTS, **kw.pop("params", {})}
    kw.update(p)
    kw["tz_name"] = p["timezone"]
    kw["tz"] = posix_timezone(p["timezone"])
    kw["tz_utc"] = utc_offset(p["timezone"])
    kw["sip_hostport"] = f"{kw['sip_server']}:{kw['sip_port']}"
    return kw


_HOST_OK = re.compile(r"^[A-Za-z0-9_.-]{1,200}(:\d{1,5})?$|^\[[0-9A-Fa-f:]{2,45}\](:\d{1,5})?$")
_LOOPBACK = re.compile(r"^(localhost|127\.\d+\.\d+\.\d+|\[::1\])(:\d+)?$", re.IGNORECASE)


def host_path(db: Session, request_host: str | None = None) -> str:
    """Адрес портала без схемы (host:port) — в таком виде его ждут Grandstream.

    Берётся из настройки. Если она пуста, используется адрес, по которому телефон сам пришёл за
    настройкой (заголовок Host): он заведомо доступен телефону. Адрес localhost не годится."""
    base = str(get_setting(db, "provisioning.base_url")).strip().rstrip("/")
    hp = re.sub(r"^https?://", "", base)
    if hp and not _LOOPBACK.match(hp):
        return hp
    host = (request_host or "").strip()
    if host and _HOST_OK.match(host) and not _LOOPBACK.match(host):
        return host
    return "" if _LOOPBACK.match(hp) else hp


def _directory_url(db: Session, request_host: str | None = None) -> str:
    hp = host_path(db, request_host)
    return f"http://{hp}/prov/directory.xml" if hp else ""


def _all_keys(db: Session, device: Device) -> list[dict[str, Any]]:
    """Кнопки аппарата: сначала набор отдела, поверх него личные кнопки (по позиции)."""
    by_pos: dict[int, dict[str, Any]] = {}
    template_id = key_template(db, device)
    if template_id:
        for k in db.scalars(
            select(KeyTemplateItem).where(KeyTemplateItem.template_id == template_id)
        ):
            by_pos[k.position] = {"n": k.position, "number": k.number, "label": k.label,
                                  "mode": k.mode}  # fmt: skip
    for dk in db.scalars(select(DeviceKey).where(DeviceKey.device_id == device.id)):
        by_pos[dk.position] = {"n": dk.position, "number": dk.number, "label": dk.label,
                               "mode": dk.mode}  # fmt: skip
    return [by_pos[n] for n in sorted(by_pos)]


def effective_keys(db: Session, device: Device, model: PhoneModel) -> list[dict[str, Any]]:
    return [k for k in _all_keys(db, device) if k["n"] <= max(model.key_count, 0)]


def module_keys(db: Session, device: Device, model: PhoneModel) -> list[dict[str, Any]]:
    """Клавиши панелей расширения: m — номер панели с 1, i — номер клавиши на панели с 1."""
    own = max(model.key_count, 0)
    if not own or not device.modules:
        return []
    per = module_capacity(model)
    top = own + per * device.modules
    out = []
    for k in _all_keys(db, device):
        if not own < k["n"] <= top:
            continue
        rel = k["n"] - own - 1
        out.append({**k, "m": rel // per + 1, "i": rel % per + 1})
    return out


def _line(
    db: Session, ext_id: int | None, required: bool
) -> tuple[str | None, str | None, str | None, str, str]:
    """(номер, имя, пароль SIP, srtp, tls) добавочного для линии."""
    if ext_id is None:
        if required:
            raise ConfigError("Устройство не привязано к добавочному номеру")
        return None, None, None, "off", "off"
    ext = db.get(Extension, ext_id)
    if ext is None or ext.is_deleted:
        if required:
            raise ConfigError("Устройство не привязано к добавочному номеру")
        return None, None, None, "off", "off"
    secret = db.scalar(select(ExtensionSecret).where(ExtensionSecret.extension_id == ext.id))
    if secret is None:
        raise ConfigError(f"У добавочного {ext.number} нет пароля SIP")
    return ext.number, ext.name, decrypt(secret.secret_value), ext.srtp_mode, ext.tls_mode


def build_context(
    db: Session, device: Device, model: PhoneModel, request_host: str | None = None
) -> dict[str, Any]:
    number, name, password, srtp, tls = _line(db, device.extension_id, True)
    n2, name2, pw2, _, _ = _line(db, device.extension2_id, False)
    server = str(get_setting(db, "provisioning.sip_server")).strip()
    if not server:
        raise ConfigError("Не задан адрес SIP-сервера: Настройки → Телефоны")
    if model.template_body == FANVIL_J6_EXAMPLE["template_body"] and (
        tls == "required" or srtp == "required"
    ):
        raise ConfigError(
            "Профиль Fanvil J6 пока проверяется только с SIP/UDP без обязательного SRTP"
        )
    params = effective_params(db, device, model)
    enc = params.pop("admin_password_enc", None)
    hp = host_path(db, request_host)
    fw_on = bool(get_setting(db, "provisioning.firmware_enabled"))
    return _context(
        mac=device.mac, model=model.name, number=number, display_name=name,
        sip_password=password, number2=n2, display_name2=name2, sip_password2=pw2,
        sip_server=server,
        sip_port=int(get_setting(db, "provisioning.sip_port")),
        ntp_server=str(get_setting(db, "provisioning.ntp_server")).strip(),
        directory_url=_directory_url(db, request_host),
        phonebook_url=f"{hp}/prov/phonebook.xml" if hp else "",
        config_server=f"{hp}/prov" if hp else "",
        firmware_server=f"{hp}/prov/firmware" if hp and fw_on else "",
        firmware_file=(model.firmware_file or "") if fw_on else "",
        timezone=str(get_setting(db, "station.timezone")), srtp=srtp, tls=tls,
        key_layout=key_layout(model), modules=device.modules,
        keys=effective_keys(db, device, model),
        module_keys=module_keys(db, device, model),
        params=params,
        admin_password=decrypt(enc) if enc else "",
    )  # fmt: skip


def render_device(
    db: Session, device: Device, model: PhoneModel, request_host: str | None = None
) -> str:
    ctx = build_context(db, device, model, request_host)
    return render(model.template_body, model.content_type, ctx)


def validate_networks(values: list[str]) -> None:
    for v in values:
        try:
            ipaddress.ip_network(v, strict=False)
        except ValueError as e:
            raise ValueError(f"«{v}» не сеть в формате CIDR, например 10.0.0.0/8") from e


def network_allowed(db: Session, ip: str | None) -> bool:
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for net in get_setting(db, "provisioning.allowed_networks"):
        try:
            if addr in ipaddress.ip_network(net, strict=False):
                return True
        except ValueError:
            continue
    return False


def firmware_from_agent(agent: str | None) -> str | None:
    m = FIRMWARE_RE.search(agent or "")
    return m.group(0) if m else None


# ---- справочник для телефонов ----------------------------------------------------------------


def visible_entries(db: Session) -> list[tuple[DirectoryEntry, str]]:
    rows = db.execute(
        select(DirectoryEntry, Extension.number)
        .join(Extension, Extension.id == DirectoryEntry.extension_id)
        .where(
            DirectoryEntry.is_deleted.is_(False),
            DirectoryEntry.show_on_phones.is_(True),
            DirectoryEntry.status == "active",
            Extension.is_deleted.is_(False),
        )
    ).all()
    return sorted(((e, n) for e, n in rows), key=lambda x: x[0].full_name.casefold())


def directory_xml(db: Session) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<YealinkIPPhoneDirectory>"]
    for e, number in visible_entries(db):
        out.append(
            f"  <DirectoryEntry><Name>{escape(e.full_name)}</Name>"
            f"<Telephone>{escape(number)}</Telephone></DirectoryEntry>"
        )
    out.append("</YealinkIPPhoneDirectory>")
    return "\n".join(out) + "\n"


def phonebook_gs_xml(db: Session) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<AddressBook>"]
    for e, number in visible_entries(db):
        out.append(
            f"  <Contact><LastName>{escape(e.full_name)}</LastName>"
            f"<Phone><phonenumber>{escape(number)}</phonenumber>"
            f"<accountindex>1</accountindex></Phone></Contact>"
        )
    out.append("</AddressBook>")
    return "\n".join(out) + "\n"


def directory_csv(db: Session) -> str:
    buf = io.StringIO()
    w = csvsafe.writer(buf, delimiter=";")
    for e, number in visible_entries(db):
        w.writerow([e.full_name, number])
    return buf.getvalue()


# ---- примеры шаблонов -------------------------------------------------------------------------

EXAMPLES: list[dict[str, Any]] = [
    {
        "name": "Yealink (пример шаблона)",
        "vendor": "Yealink",
        "file_name_pattern": "{mac}.cfg",
        "content_type": "text/plain; charset=utf-8",
        "key_count": 6,
        "note": "По документации Yealink (SIP-T3x/T4x/T5x). Клавиши аппарата — linekey, панели "
        "расширения — expansion_module. Не проверено на аппарате.",
        "template_body": (
            "#!version:1.0.0.1\n"
            "account.1.enable = 1\n"
            "account.1.label = {{ number }}\n"
            "account.1.display_name = {{ display_name }}\n"
            "account.1.auth_name = {{ number }}\n"
            "account.1.user_name = {{ number }}\n"
            "account.1.password = {{ sip_password }}\n"
            "account.1.sip_server.1.address = {{ sip_server }}\n"
            "account.1.sip_server.1.port = {{ sip_port }}\n"
            "account.1.sip_server.1.transport_type = {{ 2 if transport == 'tls' else 0 }}\n"
            "{% if number2 %}\n"
            "account.2.enable = 1\n"
            "account.2.label = {{ number2 }}\n"
            "account.2.display_name = {{ display_name2 }}\n"
            "account.2.auth_name = {{ number2 }}\n"
            "account.2.user_name = {{ number2 }}\n"
            "account.2.password = {{ sip_password2 }}\n"
            "account.2.sip_server.1.address = {{ sip_server }}\n"
            "account.2.sip_server.1.port = {{ sip_port }}\n"
            "account.2.sip_server.1.transport_type = {{ 2 if transport == 'tls' else 0 }}\n"
            "{% endif %}\n"
            "{% if tz_utc %}\n"
            "local_time.time_zone = {{ tz_utc }}\n"
            "{% endif %}\n"
            "lang.gui = {{ 'Russian' if language == 'ru' else 'English' }}\n"
            "{% if admin_password %}\n"
            "security.user_password = admin:{{ admin_password }}\n"
            "{% endif %}\n"
            "{% if ntp_server %}\n"
            "local_time.ntp_server1 = {{ ntp_server }}\n"
            "{% endif %}\n"
            "{% if config_server %}\n"
            "static.auto_provision.server.url = http://{{ config_server }}\n"
            "static.auto_provision.repeat.enable = 1\n"
            "static.auto_provision.repeat.minutes = 1440\n"
            "{% endif %}\n"
            "{% if directory_url %}\n"
            "remote_phonebook.data.1.url = {{ directory_url }}\n"
            "remote_phonebook.data.1.name = Сотрудники\n"
            "phone_setting.remote_phonebook_enable = 1\n"
            "{% endif %}\n"
            "{% for k in keys %}\n"
            "linekey.{{ k.n }}.type = {{ 16 if k.mode == 'blf' else 15 }}\n"
            "linekey.{{ k.n }}.line = {{ 2 if number2 and k.mode != 'blf' else 1 }}\n"
            "{% if k.mode == 'blf' %}\n"
            "linekey.{{ k.n }}.value = {{ k.number }}\n"
            "linekey.{{ k.n }}.label = {{ k.label or k.number }}\n"
            "{% endif %}\n"
            "{% endfor %}\n"
            "{% for k in module_keys %}\n"
            "expansion_module.{{ k.m }}.key.{{ k.i }}.type = {{ 16 if k.mode == 'blf' else 15 }}\n"
            "expansion_module.{{ k.m }}.key.{{ k.i }}.line = "
            "{{ 2 if number2 and k.mode != 'blf' else 1 }}\n"
            "{% if k.mode == 'blf' %}\n"
            "expansion_module.{{ k.m }}.key.{{ k.i }}.value = {{ k.number }}\n"
            "expansion_module.{{ k.m }}.key.{{ k.i }}.label = {{ k.label or k.number }}\n"
            "{% endif %}\n"
            "{% endfor %}\n"
        ),
    }
]


FANVIL_EXAMPLE: dict[str, Any] = {
    "name": "Fanvil (пример шаблона)",
    "vendor": "Fanvil",
    "file_name_pattern": "{mac}.cfg",
    "content_type": "text/xml; charset=utf-8",
    "key_count": 0,
    "note": "Из «Портала АТС»; там помечен как непроверенный. Часовой пояс не задаётся: "
    "формат Fanvil уточнить на аппарате.",
    "template_body": (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<VOIP_CONFIG_FILE>\n<Version>2.0003</Version>\n"
        "<GLOBAL_CONFIG_MODULE>\n<CFG_Update_Realtime>1</CFG_Update_Realtime>\n"
        "<Host_Name>{{ mac }}</Host_Name>\n"
        "{% if ntp_server %}\n<SNTP_Server>{{ ntp_server }}</SNTP_Server>\n{% endif %}\n"
        "<Language>{{ language }}</Language>\n</GLOBAL_CONFIG_MODULE>\n"
        "<SIP_CONFIG_MODULE>\n<Notify_Reboot>0</Notify_Reboot>\n<SIP_Line_List>\n"
        "<SIP_Line_List_Entry>\n<ID>SIP1</ID>\n<Enable>1</Enable>\n"
        "<Phone_Number>{{ number }}</Phone_Number>\n"
        "<Display_Name>{{ display_name or number }}</Display_Name>\n"
        "<Register_Addr>{{ sip_server }}</Register_Addr>\n"
        "<Register_Port>{{ sip_port }}</Register_Port>\n"
        "<Local_Domain>{{ sip_hostport }}</Local_Domain>\n"
        "<Register_User>{{ number }}</Register_User>\n"
        "<Register_Pswd>{{ sip_password }}</Register_Pswd>\n"
        "<Register_TTL>120</Register_TTL>\n<Enable_Reg>1</Enable_Reg>\n"
        "<Proxy_User>{{ number }}</Proxy_User>\n<Proxy_Pswd>{{ sip_password }}</Proxy_Pswd>\n"
        "</SIP_Line_List_Entry>\n</SIP_Line_List>\n</SIP_CONFIG_MODULE>\n"
        "{% if admin_password %}\n<MMI_CONFIG_MODULE>\n<Web_Authentication>1</Web_Authentication>\n"
        "<MMI_Account>\n<MMI_Account_Entry>\n<ID>Account1</ID>\n<Name>admin</Name>\n"
        "<Password>{{ admin_password }}</Password>\n<Level>10</Level>\n"
        "</MMI_Account_Entry>\n</MMI_Account>\n</MMI_CONFIG_MODULE>\n{% endif %}\n"
        "</VOIP_CONFIG_FILE>\n"
    ),
}
EXAMPLES.append(FANVIL_J6_EXAMPLE)
EXAMPLES.append(FANVIL_EXAMPLE)
EXAMPLES.extend(GRANDSTREAM_EXAMPLES)


# ---- перезагрузка аппаратов ---------------------------------------------------------------------


def phone_api(
    ip: str,
    passcode: str,
    endpoint: str,
    params: dict[str, str] | None = None,
    timeout: float = 5.0,
) -> tuple[bool, str | None, str]:
    """Запрос к управляющему интерфейсу Grandstream (Network → Remote Control → Action URI).
    Возвращает (успех, ошибка, ответ телефона — не больше 4 КБ)."""
    import urllib.error
    import urllib.parse
    import urllib.request

    q = urllib.parse.urlencode({"passcode": passcode, **(params or {})})
    try:
        ipaddress.ip_address(ip)
        with urllib.request.urlopen(  # noqa: S310  (адрес из реестра, схема http зафиксирована)
            f"http://{ip}/cgi-bin/{endpoint}?{q}", timeout=timeout
        ) as r:
            body = r.read(4096).decode("utf-8", "replace")
            ok = 200 <= r.status < 300
            return ok, None if ok else f"HTTP {r.status}", body
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, str(e)[:200], ""


def reboot_device(ip: str, admin_password: str, timeout: float = 5.0) -> tuple[bool, str | None]:
    """Команда перезагрузки Grandstream. Возвращает (успех, ошибка)."""
    ok, err, _ = phone_api(ip, admin_password, "api-sys_operation", {"request": "REBOOT"}, timeout)
    return ok, err


# команда портала → (скрипт телефона, параметры); ответ телефона показывается пользователю
PHONE_COMMANDS: dict[str, tuple[str, dict[str, str]]] = {
    "endcall": ("api-phone_operation", {"cmd": "endcall"}),
    "dnd": ("api-send_key", {"keys": "DND"}),
    "lock": ("api-send_key", {"keys": "LOCK"}),
    "unlock": ("api-send_key", {"keys": "UNLOCK"}),
    "status": ("api-get_line_status", {}),
    "reset": ("api-sys_operation", {"request": "RESET"}),
}


def pause(seconds: float) -> None:
    import time

    time.sleep(seconds)


def spawn(fn: Any) -> None:
    import threading

    threading.Thread(target=fn, daemon=True).start()
