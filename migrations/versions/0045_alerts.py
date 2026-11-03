"""аварийное оповещение: сценарии, приоритет и повторы у запусков, права

Revision ID: 0045
Revises: 0044
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = '0045'
down_revision = '0044'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alert_scenarios",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("sound_id", sa.BigInteger(), sa.ForeignKey("sound_files.id", ondelete="SET NULL")),
        sa.Column("clear_sound_id", sa.BigInteger(),
                  sa.ForeignKey("sound_files.id", ondelete="SET NULL")),
        sa.Column("mode", sa.String(16), nullable=False, server_default="sip"),
        sa.Column("group_ids", JSONB(), nullable=False, server_default="[]"),
        sa.Column("repeat_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("repeat_pause", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.CheckConstraint("kind IN ('fire', 'emergency', 'drill', 'info')",
                           name="ck_alert_scenarios_kind"),
        sa.CheckConstraint("mode IN ('sip', 'multicast')", name="ck_alert_scenarios_mode"),
        sa.CheckConstraint("repeat_count BETWEEN 1 AND 10", name="ck_alert_scenarios_repeat"),
        sa.CheckConstraint("repeat_pause BETWEEN 5 AND 600", name="ck_alert_scenarios_pause"),
    )
    op.create_index("uq_alert_scenarios_name", "alert_scenarios", ["name"], unique=True)
    op.add_column("page_jobs", sa.Column("scenario_id", sa.BigInteger(),
                                         sa.ForeignKey("alert_scenarios.id", ondelete="SET NULL")))
    op.add_column("page_jobs", sa.Column("scenario_name", sa.String(128)))
    op.add_column("page_jobs", sa.Column("kind", sa.String(16)))
    op.add_column("page_jobs", sa.Column("priority", sa.Integer(), nullable=False,
                                         server_default="0"))
    op.add_column("page_jobs", sa.Column("repeat_count", sa.Integer(), nullable=False,
                                         server_default="1"))
    op.add_column("page_jobs", sa.Column("repeat_pause", sa.Integer(), nullable=False,
                                         server_default="30"))
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO permissions (code, description) VALUES "
        "('alert.send', 'Аварийное оповещение: запуск и отбой'), "
        "('alert.manage', 'Аварийное оповещение: сценарии')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'administrator' AND p.code IN ('alert.send', 'alert.manage')"
    ))
    bind.execute(sa.text(
        "INSERT INTO role_permissions (role_id, permission_id) "
        "SELECT r.id, p.id FROM roles r CROSS JOIN permissions p "
        "WHERE r.name = 'dispatcher' AND p.code = 'alert.send'"
    ))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code IN ('alert.send', 'alert.manage'))"))
    bind.execute(sa.text("DELETE FROM permissions WHERE code IN ('alert.send', 'alert.manage')"))
    for c in ("repeat_pause", "repeat_count", "priority", "kind", "scenario_name", "scenario_id"):
        op.drop_column("page_jobs", c)
    op.drop_index("uq_alert_scenarios_name", table_name="alert_scenarios")
    op.drop_table("alert_scenarios")
