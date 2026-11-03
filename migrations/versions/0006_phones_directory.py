"""Телефоны (модели, устройства, кнопки BLF) и справочник сотрудников

Revision ID: 0006
Revises: 0005
"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


SETTINGS = [
    ("provisioning.enabled", True, "Выдавать телефонам настройки по MAC"),
    (
        "provisioning.allowed_networks",
        ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"],
        "Сети, из которых телефонам отдают настройки и справочник",
    ),
    ("provisioning.sip_server", "", "Адрес SIP-сервера, который получают телефоны"),
    ("provisioning.sip_port", 5060, "Порт SIP-сервера для телефонов"),
    ("provisioning.ntp_server", "", "Сервер времени для телефонов"),
]


def upgrade() -> None:
    op.create_table(
        "phone_models",
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("vendor", sa.String(length=64), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("firmware", sa.String(length=64), nullable=True),
        sa.Column(
            "file_name_pattern",
            sa.String(length=128),
            server_default="{mac}.cfg",
            nullable=False,
        ),
        sa.Column(
            "content_type",
            sa.String(length=64),
            server_default="text/plain; charset=utf-8",
            nullable=False,
        ),
        sa.Column("template_body", sa.Text(), server_default="", nullable=False),
        sa.Column("key_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.CheckConstraint("key_count >= 0", name=op.f("ck_phone_models_key_count")),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_phone_models_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_phone_models")),
        sa.UniqueConstraint("name", name=op.f("uq_phone_models_name")),
    )
    op.create_table(
        "devices",
        sa.Column("mac", sa.String(length=12), nullable=False),
        sa.Column("model_id", sa.BigInteger(), nullable=False),
        sa.Column("extension_id", sa.BigInteger(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("last_fetch_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_ip", sa.String(length=64), nullable=True),
        sa.Column("firmware", sa.String(length=64), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "mac ~ '^[0-9a-f]{12}$'", name=op.f("ck_devices_mac_format")
        ),
        sa.ForeignKeyConstraint(
            ["extension_id"],
            ["extensions.id"],
            name=op.f("fk_devices_extension_id_extensions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],
            ["phone_models.id"],
            name=op.f("fk_devices_model_id_phone_models"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_devices_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
    )
    op.create_index(
        "uq_devices_mac_alive",
        "devices",
        ["mac"],
        unique=True,
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.create_table(
        "directory_entries",
        sa.Column("full_name", sa.String(length=128), nullable=False),
        sa.Column("position", sa.String(length=128), nullable=True),
        sa.Column("department", sa.String(length=128), nullable=True),
        sa.Column("extension_id", sa.BigInteger(), nullable=True),
        sa.Column("mobile", sa.String(length=32), nullable=True),
        sa.Column("substitute_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "show_on_phones", sa.Boolean(), server_default="true", nullable=False
        ),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("is_deleted", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["extension_id"],
            ["extensions.id"],
            name=op.f("fk_directory_entries_extension_id_extensions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["substitute_id"],
            ["directory_entries.id"],
            name=op.f("fk_directory_entries_substitute_id_directory_entries"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_directory_entries_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_directory_entries")),
    )
    op.create_table(
        "device_keys",
        sa.Column("device_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=32), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint("position >= 1", name=op.f("ck_device_keys_position")),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_device_keys_device_id_devices"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_keys")),
        sa.UniqueConstraint(
            "device_id", "position", name=op.f("uq_device_keys_device_id")
        ),
    )
    bind = op.get_bind()
    for key, value, description in SETTINGS:
        bind.execute(
            sa.text(
                "INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"
            ),
            {"k": key, "v": json.dumps(value), "d": description},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key LIKE 'provisioning.%'")
    op.drop_table("device_keys")
    op.drop_table("directory_entries")
    op.drop_index(
        "uq_devices_mac_alive",
        table_name="devices",
        postgresql_where=sa.text("NOT is_deleted"),
    )
    op.drop_table("devices")
    op.drop_table("phone_models")
