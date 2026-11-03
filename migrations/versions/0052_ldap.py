"""справочник из каталога LDAP/Active Directory: поле ldap_dn и настройки подключения

Revision ID: 0052
Revises: 0051
"""
import sqlalchemy as sa
from alembic import op

revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None

FILTER = ("(&(objectCategory=person)(objectClass=user)"
          "(!(userAccountControl:1.2.840.113556.1.4.803:=2)))")
SETTINGS = [
    ("ldap.enabled", "false", "Подтягивать справочник из каталога LDAP / Active Directory"),
    ("ldap.host", '""', "Адрес контроллера домена или сервера LDAP"),
    ("ldap.port", "389", "Порт: 389 (LDAP, StartTLS) или 636 (LDAPS)"),
    ("ldap.security", '"starttls"', "Защита соединения: none, starttls или ldaps"),
    ("ldap.verify_cert", "true", "Проверять сертификат сервера каталога"),
    ("ldap.bind_dn", '""', "Учётная запись только для чтения: DN или user@domain"),
    ("ldap.base_dn", '""', "Ветка каталога, откуда брать сотрудников, например OU=Staff,DC=corp,DC=local"),
    ("ldap.filter", '"' + FILTER.replace('"', '\\"') + '"', "Фильтр LDAP; по умолчанию активные учётные записи людей AD"),
    ("ldap.attr_name", '"displayName"', "Атрибут: ФИО"),
    ("ldap.attr_position", '"title"', "Атрибут: должность"),
    ("ldap.attr_department", '"department"', "Атрибут: подразделение"),
    ("ldap.attr_phone", '"telephoneNumber"', "Атрибут: внутренний номер"),
    ("ldap.attr_mobile", '"mobile"', "Атрибут: мобильный телефон"),
    ("ldap.remove_missing", "false", "Убирать из справочника тех, кого больше нет в каталоге"),
    ("ldap.sync_hours", "0", "Обновлять справочник автоматически раз в N часов; 0 — только вручную"),
    ("ldap.last_sync", "{}", "Итог последнего обновления справочника из каталога"),
]


def upgrade() -> None:
    op.add_column("directory_entries", sa.Column("ldap_dn", sa.String(512)))
    op.create_index(
        "uq_directory_entries_ldap_dn", "directory_entries", ["ldap_dn"], unique=True,
        postgresql_where=sa.text("ldap_dn IS NOT NULL"),
    )
    bind = op.get_bind()
    for key, value, desc in SETTINGS:
        bind.execute(
            sa.text("INSERT INTO settings (key, value, description) "
                    "VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM settings WHERE key LIKE 'ldap.%'"))
    op.drop_index("uq_directory_entries_ldap_dn", table_name="directory_entries")
    op.drop_column("directory_entries", "ldap_dn")
