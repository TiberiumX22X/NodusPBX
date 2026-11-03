"""справочник: почта, статус «уволен», источник 1С (OData / файл)

Revision ID: 0053
Revises: 0052
"""
import sqlalchemy as sa
from alembic import op

revision = '0053'
down_revision = '0052'
branch_labels = None
depends_on = None

OLD_FILTER = ("(&(objectCategory=person)(objectClass=user)"
              "(!(userAccountControl:1.2.840.113556.1.4.803:=2)))")
NEW_FILTER = "(&(objectCategory=person)(objectClass=user))"
SETTINGS = [
    ("ldap.attr_email", '"mail"', "Атрибут: электронная почта"),
    ("onec.enabled", "false", "Подтягивать справочник из 1С"),
    ("onec.url", '""', "Адрес OData 1С, например https://1c.corp.local/zup/odata/standard.odata"),
    ("onec.user", '""', "Пользователь 1С только для чтения"),
    ("onec.verify_cert", "true", "Проверять сертификат сервера 1С"),
    ("onec.entity", '"Catalog_Сотрудники"', "Имя таблицы 1С, откуда брать сотрудников"),
    ("onec.f_key", '"Ref_Key"', "Поле 1С: уникальный ключ записи"),
    ("onec.f_name", '"Description"', "Поле 1С: ФИО"),
    ("onec.f_position", '"Должность"', "Поле 1С: должность"),
    ("onec.f_department", '"Подразделение"', "Поле 1С: подразделение"),
    ("onec.f_phone", '"Телефон"', "Поле 1С: внутренний номер"),
    ("onec.f_mobile", '"Мобильный"', "Поле 1С: мобильный телефон"),
    ("onec.f_email", '"Почта"', "Поле 1С: электронная почта"),
    ("onec.f_dismissed", '"ДатаУвольнения"', "Поле 1С: дата увольнения или признак «уволен»"),
    ("onec.remove_missing", "false", "Убирать из справочника тех, кого больше нет в 1С"),
    ("onec.sync_hours", "0", "Обновлять справочник из 1С раз в N часов; 0 — только вручную"),
    ("onec.last_sync", "{}", "Итог последнего обновления справочника из 1С"),
]


def upgrade() -> None:
    op.add_column("directory_entries", sa.Column("email", sa.String(254)))
    op.add_column("directory_entries", sa.Column(
        "status", sa.String(16), nullable=False, server_default="active"))
    op.add_column("directory_entries", sa.Column("dismissed_at", sa.DateTime(timezone=True)))
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )
    # прежний фильтр прятал отключённые учётные записи: теперь они нужны, чтобы пометить уволенных
    bind.execute(
        sa.text("UPDATE settings SET value = CAST(:n AS jsonb) "
                "WHERE key = 'ldap.filter' AND value = CAST(:o AS jsonb)"),
        {"n": '"' + NEW_FILTER + '"', "o": '"' + OLD_FILTER + '"'},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM settings WHERE key LIKE 'onec.%' OR key = 'ldap.attr_email'"))
    op.drop_column("directory_entries", "dismissed_at")
    op.drop_column("directory_entries", "status")
    op.drop_column("directory_entries", "email")
