# ruff: noqa: E501
"""Fanvil J6: TXT syntax observed on firmware 2.12.22.2; import needs live acceptance."""

FANVIL_J6_EXAMPLE = {
    "name": "Fanvil J6 (TXT, EXT 3 страницы)",
    "vendor": "Fanvil",
    "file_name_pattern": "{mac}.cfg",
    "content_type": "text/plain; charset=utf-8",
    "key_count": 18,
    "key_layout": {
        "phone_page_size": 9,
        "module_page_size": 20,
        "module_pages": 3,
        "max_modules": 1,
    },
    "params": {"auto_answer": False},
    "note": "Fanvil J6 2.12.22.2: SIP1/2, EXT 3×20, NTP/UTC, язык, яркость, заставка, "
    "форматы даты/времени и автоответ. Яркость 0–100% преобразуется в 1–16; "
    "заставка включается через 2 часа. check-sync может перезагрузить аппарат. "
    "Bluetooth, VLAN, пароль веба и непустой справочник этим профилем пока не задаются.",
    "template_body": """<<VOIP CONFIG FILE>>Version:2.0000000000
<AUTOUPDATE CONFIG MODULE>
{% if config_server %}
Flash Server IP :http://{{ config_server }}
Flash File Name :{{ mac }}.cfg
Flash Protocol :4
Flash Mode :1
{% endif %}
<PHONE FEATURE MODULE>
--Display Input--  :
LCD Luminance Level:{{ [1, (brightness * 16 + 50) // 100] | max }}
Default Language :{{ language }}
--DateTime Display--:
Time Display Style :{{ 0 if time_format else 1 }}
Date Display Style :{{ [0, 2, 4, 6, 8, 9][date_format] }}
--DateTime Config--:
Enable SNTP :1
{% if tz_utc %}
Time Zone :{{ (tz_utc.split(':')[0]|int)*4 + ((tz_utc.split(':')[1]|int)//15 * (-1 if tz_utc.startswith('-') else 1) if ':' in tz_utc else 0) }}
Time Zone Name :UTC{{ tz_utc }}
DST Type :0
{% endif %}
{% if ntp_server %}
SNTP Server :{{ ntp_server }}
{% endif %}
<SIP CONFIG MODULE>
--SIP Line List--  :
{% for line, num, label, secret in [(1, number, display_name, sip_password), (2, number2, display_name2, sip_password2)] %}
SIP{{ line }} Phone Number :{{ num or '' }}
SIP{{ line }} Display Name :{{ label or num or '' }}
SIP{{ line }} Sip Name :{{ num or '' }}
SIP{{ line }} Register Addr :{{ sip_server if num else '' }}
SIP{{ line }} Register Port :{{ sip_port }}
SIP{{ line }} Register User :{{ num or '' }}
SIP{{ line }} Register Pswd :{{ secret or '' }}
SIP{{ line }} Register TTL :120
SIP{{ line }} Transport :0
SIP{{ line }} Auto Answer :{{ 1 if num and auto_answer else 0 }}
SIP{{ line }} Enable Reg :{{ 1 if num else 0 }}
SIP{{ line }} Need Reg On :{{ 1 if num else 0 }}
{% endfor %}
<UI MAINTAIN CONFIG MODULE>
Timeout To Screensaver :{{ 7200 if screensaver else 0 }}
<DSSKEY CONFIG MODULE>
SideKey Page Num :2
{% for page in range(1, 3) %}
--Sidekey Config{{ page }}--:
{% for i in range(1, 10) %}
{% set pos = (page-1)*9+i %}
{% set k = keys | selectattr('n', 'equalto', pos) | first | default(none) %}
Fkey{{ i }} Type :{{ 1 if k and k.mode == 'blf' else (2 if k else 0) }}
Fkey{{ i }} Value :{% if k %}{{ k.number ~ '@1/bc**' ~ k.number if k.mode == 'blf' else ('SIP2' if number2 and k.number == number2 else 'SIP1') }}{% endif %}

Fkey{{ i }} Title :{{ (k.label or k.number) if k else '' }}
Fkey{{ i }} ICON :Green
{% endfor %}
{% endfor %}
{% for page in range(1, 4) %}
--Extern Console{{ page }}--:
{% for i in range(1, 21) %}
{% set pos = (page-1)*20+i %}
{% set k = module_keys | selectattr('i', 'equalto', pos) | first | default(none) %}
exKey{{ i }} Type :{{ 1 if k and k.mode == 'blf' else (2 if k else 0) }}
exKey{{ i }} Value :{% if k %}{{ k.number ~ '@1/bc**' ~ k.number if k.mode == 'blf' else ('SIP2' if number2 and k.number == number2 else 'SIP1') }}{% endif %}

exKey{{ i }} Title :{{ (k.label or k.number) if k else '' }}
exKey{{ i }} ICON :Green
{% endfor %}
{% endfor %}
<<END OF FILE>>
""",
}
