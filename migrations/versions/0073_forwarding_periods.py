"""Точное время, таймер и временное замещение переадресации."""
import sqlalchemy as sa
from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("call_forwards", sa.Column("starts_at", sa.DateTime(), nullable=True))
    op.add_column("call_forwards", sa.Column("ends_at", sa.DateTime(), nullable=True))
    op.add_column("call_forwards", sa.Column("timeout_seconds", sa.Integer(), nullable=True))
    op.add_column("call_forwards", sa.Column("temporary", sa.JSON(), nullable=True))
    op.create_check_constraint("timeout_seconds", "call_forwards", "timeout_seconds IS NULL OR timeout_seconds BETWEEN 5 AND 600")

def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM call_forwards WHERE temporary IS NOT NULL OR starts_at IS NOT NULL OR ends_at IS NOT NULL OR timeout_seconds IS NOT NULL")):
        raise RuntimeError("Сначала удалите расширенные настройки переадресации")
    op.drop_constraint(op.f("ck_call_forwards_timeout_seconds"), "call_forwards", type_="check")
    for name in ("temporary", "timeout_seconds", "ends_at", "starts_at"):
        op.drop_column("call_forwards", name)
