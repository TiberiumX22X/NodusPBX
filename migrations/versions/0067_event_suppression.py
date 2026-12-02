"""Ручное закрытие текущей проблемы до её восстановления.

Revision ID: 0067
Revises: 0066
"""

import sqlalchemy as sa
from alembic import op

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("recovery_managed", sa.Boolean(),
                                     nullable=False, server_default=sa.false()))
    op.add_column("events", sa.Column("suppressed", sa.Boolean(),
                                     nullable=False, server_default=sa.false()))
    # Existing active conditions must respect a close immediately after updating,
    # even before the next background check has adopted recovery tracking.
    codes = (
        "phone_offline", "phones_mass_drop", "trunk_down", "memory_high", "memory_growth",
        "fds_high", "task_failed", "service_down", "service_hung", "fw_no_nft",
        "ast_wait_expired", "transcribe_not_ready", "ha_peer_lost", "ha_replication_lag",
        "recsync_failed", "archive_failed", "backup_failed", "disk_unavailable", "disk_full",
        "autoclean_stuck", "login_burst", "logs_big", "call_quality", "sip_ban",
        "tls_expiring", "transcribe_failing", "transcribe_model", "time_unsynced",
        "ldap_sync_failed", "onec_sync_failed",
    )
    events = sa.table("events", sa.column("code", sa.String()), sa.column("resolved_at"),
                      sa.column("recovery_managed", sa.Boolean()))
    op.execute(events.update().where(events.c.resolved_at.is_(None), events.c.code.in_(codes))
               .values(recovery_managed=True))
    op.drop_index("uq_events_open", table_name="events")
    op.create_index("uq_events_open", "events", ["code", "dedupe_key"], unique=True,
                    postgresql_where=sa.text("resolved_at IS NULL OR suppressed"))


def downgrade() -> None:
    op.drop_index("uq_events_open", table_name="events")
    op.create_index("uq_events_open", "events", ["code", "dedupe_key"], unique=True,
                    postgresql_where=sa.text("resolved_at IS NULL"))
    op.drop_column("events", "suppressed")
    op.drop_column("events", "recovery_managed")
