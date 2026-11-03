"""Секреты станции, сертификат, подключение хранилища архива из портала

Revision ID: 0032
Revises: 0031
"""
import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

SETTINGS = [
    ("archive.share", '""', "SMB: имя общей папки; NFS: путь экспорта на сервере (подключается из портала)"),
]


def upgrade() -> None:
    op.create_table(
        "station_secrets",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("value_enc", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_by", sa.BigInteger(), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name=op.f("fk_station_secrets_updated_by_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_station_secrets")),
        sa.UniqueConstraint("key", name=op.f("uq_station_secrets_key")),
    )
    op.create_table(
        "tls_certificate",
        sa.Column("cert_pem", sa.Text(), nullable=True),
        sa.Column("chain_pem", sa.Text(), nullable=True),
        sa.Column("key_enc", sa.Text(), nullable=True),
        sa.Column("pending_key_enc", sa.Text(), nullable=True),
        sa.Column("subject", sa.String(length=256), nullable=True),
        sa.Column("issuer", sa.String(length=256), nullable=True),
        sa.Column("sans", sa.Text(), nullable=True),
        sa.Column("not_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fingerprint", sa.String(length=95), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=True),
        sa.Column("https_enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_tls_certificate_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tls_certificate")),
    )
    op.execute("INSERT INTO tls_certificate (id) OVERRIDING SYSTEM VALUE VALUES (1)")
    for key, value, desc in SETTINGS:
        op.get_bind().execute(
            sa.text("INSERT INTO settings (key, value, description) VALUES (:k, CAST(:v AS jsonb), :d)"),
            {"k": key, "v": value, "d": desc},
        )


def downgrade() -> None:
    op.execute("DELETE FROM settings WHERE key = 'archive.share'")
    op.drop_table("tls_certificate")
    op.drop_table("station_secrets")
