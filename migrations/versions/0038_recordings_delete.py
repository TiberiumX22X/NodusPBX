"""право на удаление записей разговоров

Revision ID: 0038
Revises: 0037
"""
import sqlalchemy as sa
from alembic import op

revision = '0038'
down_revision = '0037'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO permissions (code, description) VALUES "
        "('recordings.delete', 'Записи разговоров: удаление')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code = 'recordings.delete'"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = 'recordings.delete')"))
    bind.execute(sa.text("DELETE FROM permissions WHERE code = 'recordings.delete'"))
