"""Начальные значения и защита журнала действий

Revision ID: 0002
Revises: 0001
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# Начальные значения. Всё это правится в интерфейсе; здесь только отправная точка.
SETTINGS = [
    (
        "station.timezone",
        "Asia/Yekaterinburg",
        "Часовой пояс станции для показа времени",
    ),
    ("calls.max_concurrent", 150, "Одновременных звонков на узле"),
    ("calls.pool_regular", 50, "Каналов, зарезервированных под обычные звонки"),
    ("paging.sip_pool", 100, "Каналов пула SIP-оповещения"),
    ("recordings.retention_days", 60, "Срок хранения записей, суток"),
    ("extensions.default_max_registrations", 5, "Регистраций на номер по умолчанию"),
    ("antifraud.mode", "observe", "Режим антифрода: observe или block"),
    ("antifraud.observe_days", 14, "Срок режима наблюдения, суток"),
]

ROLES = [
    ("administrator", "Администратор", True),
    ("operator", "Оператор", True),
    ("dispatcher", "Диспетчер", True),
    ("auditor", "Аудитор", True),
]

# Каталог прав. Какая роль что получает, настраивается в портале (кроме администратора).
PERMISSIONS = [
    ("users.manage", "Пользователи и роли"),
    ("settings.edit", "Общие настройки"),
    ("extensions.edit", "Добавочные и номерной план"),
    ("devices.edit", "Телефоны и провижининг"),
    ("routes.edit", "Маршруты, транки, группы вызова"),
    ("paging.send", "Оповещение"),
    ("recordings.listen", "Прослушивание записей"),
    ("calls.monitor", "Прослушивание, подсказка, вмешательство в звонок"),
    ("antifraud.view", "Просмотр антифрода"),
    ("antifraud.manage", "Правила антифрода и списки номеров"),
    ("dispatcher.use", "Рабочее место диспетчера"),
    ("reports.view", "Отчёты и KPI"),
    ("audit.view", "Журнал действий"),
    ("nodes.manage", "Узлы, копии, обновления"),
]


def upgrade() -> None:
    bind = op.get_bind()
    meta = sa.MetaData()
    settings = sa.Table(
        "settings",
        meta,
        sa.Column("key", sa.String),
        sa.Column("value", sa.JSON),
        sa.Column("description", sa.Text),
    )
    roles = sa.Table(
        "roles",
        meta,
        sa.Column("id", sa.BigInteger),
        sa.Column("name", sa.String),
        sa.Column("description", sa.Text),
        sa.Column("is_system", sa.Boolean),
    )
    permissions = sa.Table(
        "permissions",
        meta,
        sa.Column("id", sa.BigInteger),
        sa.Column("code", sa.String),
        sa.Column("description", sa.Text),
    )
    role_permissions = sa.Table(
        "role_permissions",
        meta,
        sa.Column("role_id", sa.BigInteger),
        sa.Column("permission_id", sa.BigInteger),
    )

    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, description) "
                "VALUES (:k, CAST(:v AS jsonb), :d)"
            ),
            {"k": key, "v": json.dumps(value), "d": desc},
        )
    op.bulk_insert(
        roles, [{"name": n, "description": d, "is_system": s} for n, d, s in ROLES]
    )
    op.bulk_insert(permissions, [{"code": c, "description": d} for c, d in PERMISSIONS])
    # администратор получает все права; остальным права назначает администратор в портале
    bind.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) "
            "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p WHERE r.name = 'administrator'"
        )
    )
    bind.execute(sa.text("INSERT INTO install_info (id) VALUES (1)"))

    # журнал действий: только добавление
    op.execute(
        """
        CREATE FUNCTION audit_log_immutable() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log: изменение и удаление записей запрещены';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log "
        "FOR EACH ROW EXECUTE FUNCTION audit_log_immutable()"
    )
    op.execute(
        "CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log "
        "FOR EACH STATEMENT EXECUTE FUNCTION audit_log_immutable()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_log_no_truncate ON audit_log")
    op.execute("DROP TRIGGER audit_log_no_change ON audit_log")
    op.execute("DROP FUNCTION audit_log_immutable()")
    op.execute("DELETE FROM install_info")
    op.execute("DELETE FROM role_permissions")
    op.execute("DELETE FROM permissions")
    op.execute("DELETE FROM roles")
    op.execute("DELETE FROM settings")
