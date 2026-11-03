"""переадресация добавочных

Revision ID: 0040
Revises: 0039
"""
import sqlalchemy as sa
from alembic import op

revision = '0040'
down_revision = '0039'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "call_forwards",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("extension_id", sa.BigInteger(),
                  sa.ForeignKey("extensions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("condition", sa.String(16), nullable=False),
        sa.Column("dest_type", sa.String(16), nullable=False),
        sa.Column("dest_id", sa.BigInteger()),
        sa.Column("dest_number", sa.String(32)),
        sa.Column("starts_on", sa.Date()),
        sa.Column("ends_on", sa.Date()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("note", sa.String(255)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_by", sa.BigInteger(),
                  sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.UniqueConstraint("extension_id", "condition",
                            name="uq_call_forwards_extension_id"),
        sa.CheckConstraint("condition IN ('always', 'busy', 'no_answer', 'unavailable')",
                           name="ck_call_forwards_condition"),
        sa.CheckConstraint("dest_type IN ('extension', 'ring_group', 'external')",
                           name="ck_call_forwards_dest_type"),
    )
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO permissions (code, description) VALUES "
        "('forwarding.edit', 'Переадресация добавочных: просмотр и правка')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code = 'forwarding.edit'"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = 'forwarding.edit')"))
    bind.execute(sa.text("DELETE FROM permissions WHERE code = 'forwarding.edit'"))
    op.drop_table("call_forwards")
