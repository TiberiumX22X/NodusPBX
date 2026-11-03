"""Готовые шаблоны Grandstream (формат P-value, файл cfg<MAC>.xml).

Номера P подтверждены на действующих аппаратах (архив «Портал АТС», 2026). Шаблон лежит
в базе, как любой другой, и правится в портале; здесь только заготовки для кнопки «Создать
из примера».
"""

from __future__ import annotations

from typing import Any

HEAD = """<?xml version="1.0" encoding="UTF-8" ?>
<gs_provision version="1">
<mac>{{ mac }}</mac>
<config version="1">
<P91>1</P91>
{% if phonebook_url %}
<P330>2</P330>
<P331>{{ phonebook_url }}</P331>
<P333>0</P333>
{% endif %}
<P271>1</P271>
<P270>{{ display_name or number }}</P270>
<P47>{{ sip_hostport }}</P47>
<P35>{{ number }}</P35>
<P36>{{ number }}</P36>
<P34>{{ sip_password }}</P34>
<P3>{{ display_name or number }}</P3>
<P31>1</P31>
<P191>0</P191>
<P130>0</P130>
<P90>0</P90>
<P298>{{ 1 if auto_answer else 0 }}</P298>
<P2356>answer-after=0</P2356>
<P57>0</P57><P58>8</P58><P59>18</P59><P60>2</P60><P61>9</P61><P62>98</P62><P46>4</P46>
<P72>#</P72>
{% if number2 %}
<P401>1</P401>
<P417>{{ display_name2 or number2 }}</P417>
<P402>{{ sip_hostport }}</P402>
<P404>{{ number2 }}</P404>
<P405>{{ number2 }}</P405>
<P406>{{ sip_password2 }}</P406>
<P407>{{ display_name2 or number2 }}</P407>
<P410>1</P410>
<P420>0</P420>
<P448>0</P448>
<P425>0</P425>
<P438>{{ 1 if auto_answer else 0 }}</P438>
<P2456>answer-after=0</P2456>
<P451>0</P451><P452>8</P452><P453>18</P453><P454>2</P454><P455>9</P455><P456>98</P456><P457>4</P457>
<P492>#</P492>
{% else %}
<P401>0</P401>
{% endif %}
"""

KEYS_1610 = """{% set LK = [(1363,1364,1465,1466), (1365,1366,1467,1468)] %}
{% for k in keys if k.n <= 2 %}
{% set p = LK[k.n - 1] %}
<P{{ p[0] }}>{{ 'blf' if k.mode == 'blf' else 'line' }}</P{{ p[0] }}>
<P{{ p[1] }}>1</P{{ p[1] }}>
<P{{ p[2] }}>{{ k.label or k.number }}</P{{ p[2] }}>
<P{{ p[3] }}>{{ k.number }}</P{{ p[3] }}>
{% endfor %}
"""

# Ячейки клавиш у GXP2170 и GRP26xx устроены одинаково (экспорты настоящих аппаратов, 22.10.2026):
# 1-6 — группы P1363.. (режим, линия; подпись P1465.., номер P1466..), 7 и далее — по четыре подряд
# от P23800 (режим, линия, подпись, номер). Линия считается с нуля. Коды режимов разные:
#   GXP2170: линия 0; BLF 11 в ячейках 1-12 (физические), 1 в ячейках 13+ (виртуальные) — сверено;
#   GRP26xx: линия 31, «нет» -1 — сверено; BLF = 1 — предположение (как у виртуальных клавиш
#   GXP), проверить лампочкой на аппарате.
# Ячейка 1 занята первой линией (2 — второй, если она есть), клавиши портала идут дальше.
_KEYS = """<P501>0</P501><P601>0</P601><P1701>0</P1701><P1801>0</P1801>
<P538>0</P538><P638>0</P638><P1738>0</P1738><P1838>0</P1838>
<P1363>{LINE}</P1363><P1364>0</P1364>
{% set off = 2 if number2 else 1 %}
{% if number2 %}<P1365>{LINE}</P1365><P1366>1</P1366>{% endif %}
{% for k in keys if k.n <= 48 %}
{% set c = k.n + off %}
{% if c <= 6 %}
{% set m = 1363 + 2 * (c - 1) %}{% set t = 1465 + 2 * (c - 1) %}
{% else %}
{% set m = 23800 + 4 * (c - 7) %}{% set t = m + 2 %}
{% endif %}
<P{{ m }}>{{ (BLFEXPR) if k.mode == 'blf' else {LINE} }}</P{{ m }}>
<P{{ m + 1 }}>0</P{{ m + 1 }}>
<P{{ t }}>{{ k.label or k.number }}</P{{ t }}>
<P{{ t + 1 }}>{{ k.number }}</P{{ t + 1 }}>
{% endfor %}
"""


def _keys(line: int, blf_expr: str) -> str:
    return _KEYS.replace("{LINE}", str(line)).replace("BLFEXPR", blf_expr)


KEYS_2170 = _keys(0, "11 if c <= 12 else 1")
KEYS_GRP = _keys(31, "1")

TAIL = """{% if admin_password %}
<P2>{{ admin_password }}</P2>
{% endif %}
<P6767>1</P6767>
{% if firmware_server %}
<P192>{{ firmware_server }}{FW_FILE}</P192>
{% endif %}
<P212>1</P212>
<P193>10080</P193>
<P194>1</P194>
<P238>0</P238>
<P32050>1</P32050>
<P32051>0</P32051>
<P32052>any</P32052>
<P1561>1</P1561>
<P1565>0</P1565>
<P1549>1</P1549>
{COLOR}{% if config_server %}
<P237>{{ config_server }}</P237>
{% endif %}
<P1362>{{ language }}</P1362>
<P1650>1</P1650>
{% if ntp_server %}
<P30>{{ ntp_server }}</P30>
{% endif %}
<P64>{{ tz }}</P64>
<P8300>{{ vlan_dhcp }}</P8300>
<P22174>{{ vlan_manual }}</P22174>
<P51>{{ vlan_tag }}</P51>
<P87>{{ vlan_priority }}</P87>
<P102>{{ date_format }}</P102>
<P122>{{ time_format }}</P122>
</config>
</gs_provision>
"""

COLOR = """<P2918>{{ 1 if screensaver else 0 }}</P2918>
<P334>{{ brightness }}</P334>
<P335>{{ brightness }}</P335>
<P2910>{{ 1 if bluetooth else 0 }}</P2910>
"""


def _tail(fw_file: bool, color: bool) -> str:
    return TAIL.replace(
        "{FW_FILE}", "{{ '/' ~ firmware_file if firmware_file else '' }}" if fw_file else ""
    ).replace("{COLOR}", COLOR if color else "")


# Для всех трёх: часть Action URI (P32050–P32052) разрешает команды с любого адреса, потому что
# при двух узлах команду шлёт физический адрес сервера, а не общий. P1561=1 — Click-To-Dial
# («Позвонить с аппарата»), P1565=0 — клавиша Mute работает как DND (коды сняты с GRP2636).
GRANDSTREAM_EXAMPLES: list[dict[str, Any]] = [
    {
        "name": "Grandstream GXP1610 / GXP1620",
        "vendor": "Grandstream",
        "file_name_pattern": "cfg{mac}.xml",
        "content_type": "text/xml; charset=utf-8",
        "key_count": 2,
        "note": "Две линии, две клавиши BLF. Шаблон из «Портала АТС».",
        "template_body": HEAD + KEYS_1610 + _tail(False, False),
    },
    {
        "name": "Grandstream GXP2170",
        "vendor": "Grandstream",
        "file_name_pattern": "cfg{mac}.xml",
        "content_type": "text/xml; charset=utf-8",
        "key_count": 16,
        "note": "Две линии, до 16 клавиш BLF, яркость, заставка, Bluetooth.",
        "template_body": HEAD + KEYS_2170 + _tail(False, True),
    },
    {
        "name": "Grandstream GRP2613 / GRP2615 / GRP2636",
        "vendor": "Grandstream",
        "file_name_pattern": "cfg{mac}.xml",
        "content_type": "text/xml; charset=utf-8",
        "key_count": 16,
        "note": "Клавиши в тех же ячейках, что у GXP2170. Код BLF (1) не проверен лампочкой: "
        "проверьте на аппарате. Прошивка указывается именем файла. Wi-Fi пока не настраивается.",
        "template_body": HEAD + KEYS_GRP + _tail(True, True),
    },
]
