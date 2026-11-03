"""внешний syslog, события входа, перезагрузки и размера журналов

Revision ID: 0057
Revises: 0056
"""
import sqlalchemy as sa
from alembic import op

revision = '0057'
down_revision = '0056'
branch_labels = None
depends_on = None

SETTINGS = [
    ("syslog.enabled", "false", "Пересылать журнал действий и события на внешний syslog-сервер"),
    ("syslog.host", '""', "Адрес syslog-сервера (SIEM, Zabbix, rsyslog)"),
    ("syslog.port", "514", "Порт syslog-сервера"),
    ("syslog.protocol", '"udp"', "Протокол пересылки: udp или tcp"),
    ("syslog.state", "{}", "Служебное: до какой записи журнала всё уже отправлено"),
    ("security.fail_burst", "15",
     "Событие, если за 5 минут столько неудачных входов в портал; 0 — не следить"),
    ("logs.warn_mb", "2048",
     "Событие, если журналы станции (Asterisk и системный) занимают больше, МБ; 0 — не следить"),
    ("health.state", "{}", "Служебное: что станция запомнила для контроля входов и перезагрузок"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )
    bind.execute(sa.text(
        "INSERT INTO permissions (code, description) VALUES "
        "('health.view', 'Состояние станции (светофор) без доступа к журналу действий')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code = 'health.view'"
    ))


def downgrade() -> None:
    keys = ", ".join(f"'{k}'" for k, _, _ in SETTINGS)
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = 'health.view')"))
    bind.execute(sa.text("DELETE FROM permissions WHERE code = 'health.view'"))
    bind.execute(sa.text(f"DELETE FROM settings WHERE key IN ({keys})"))
