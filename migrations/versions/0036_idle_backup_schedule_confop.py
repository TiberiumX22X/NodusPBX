"""автовыход, расписание копий, второй фактор по желанию, роль оператора конференций

Revision ID: 0036
Revises: 0035
"""
import sqlalchemy as sa
from alembic import op

revision = '0036'
down_revision = '0035'
branch_labels = None
depends_on = None

SETTINGS = [
    ("auth.idle_timeout_minutes", "30", "Автовыход из портала при бездействии, минут (0 — не выходить)"),
    ("auth.totp_allow_skip", "true", "Разрешить пропустить настройку второго фактора (включить позже в портале)"),
    ("backup.schedule", '"daily"', "Расписание копий: daily, weekly или days"),
    ("backup.weekday", '"пн"', "День недели для еженедельной копии (пн вт ср чт пт сб вс)"),
    ("antifraud.numberplan_files", "[]", "Загруженные файлы реестра нумерации (имя, строки, время)"),
    ("backup.days", '["пн", "ср", "пт"]', "Дни недели для копий по выбранным дням"),
]


def upgrade() -> None:
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )
    bind.execute(sa.text(
        "UPDATE settings SET description = 'Делать автоматические резервные копии' WHERE key = 'backup.enabled'"
    ))
    bind.execute(sa.text(
        "INSERT INTO permissions (code, description) VALUES "
        "('conferences.operate', 'Конференции: участники, вызов групп, заглушение (без правки комнат)')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code = 'conferences.operate'"
    ))
    bind.execute(sa.text(
        "INSERT INTO roles (name, description, is_system) "
        "VALUES ('conference_operator', 'Оператор конференций', true)"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'conference_operator' AND p.code = 'conferences.operate'"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = 'conferences.operate')"))
    bind.execute(sa.text("UPDATE users SET role_id = (SELECT id FROM roles WHERE name = 'operator') "
                         "WHERE role_id = (SELECT id FROM roles WHERE name = 'conference_operator')"))
    bind.execute(sa.text("DELETE FROM roles WHERE name = 'conference_operator'"))
    bind.execute(sa.text("DELETE FROM permissions WHERE code = 'conferences.operate'"))
    bind.execute(sa.text("DELETE FROM settings WHERE key IN ('auth.idle_timeout_minutes', "
                         "'auth.totp_allow_skip', 'antifraud.numberplan_files', 'backup.schedule', 'backup.weekday', 'backup.days')"))
