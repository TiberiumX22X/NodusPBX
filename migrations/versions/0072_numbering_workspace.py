"""Точное совпадение исключения набора. Revision 0072 after 0071."""

import sqlalchemy as sa
from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dial_rules",
        sa.Column("match_type", sa.String(8), nullable=False, server_default="prefix"),
    )
    op.create_check_constraint(
        "match_type", "dial_rules", "match_type IN ('prefix', 'exact')"
    )


def downgrade() -> None:
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM dial_rules WHERE match_type='exact'")
    ):
        raise RuntimeError(
            "Перед откатом удалите или явно преобразуйте точные исключения: "
            "их нельзя автоматически расширять до префиксов"
        )
    op.drop_constraint(op.f("ck_dial_rules_match_type"), "dial_rules", type_="check")
    op.drop_column("dial_rules", "match_type")
