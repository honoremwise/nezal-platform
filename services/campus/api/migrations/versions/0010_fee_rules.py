"""Fee rules (application fees, late payment charges per missed instalment, resit fees, how to pay), and more
than one resit per module.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

MONEY = sa.Numeric(14, 2)


def upgrade() -> None:
    op.add_column("businesses", sa.Column("payment_instructions", sa.Text(), nullable=True))
    op.add_column("businesses", sa.Column("late_penalty_kind", sa.String(8), nullable=True))
    op.add_column("businesses", sa.Column("late_penalty_value", MONEY, nullable=True))
    op.add_column("businesses", sa.Column("late_grace_days", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("businesses", sa.Column("resit_fee", MONEY, nullable=True))
    op.add_column("intakes", sa.Column("application_fee", MONEY, nullable=True))
    op.add_column("applications", sa.Column("fee", MONEY, nullable=True))
    op.add_column("applications", sa.Column("fee_status", sa.String(8), nullable=True))
    op.add_column("applications", sa.Column("fee_reference", sa.String(80), nullable=True))
    op.add_column("applications", sa.Column("fee_paid_on", sa.Date(), nullable=True))
    op.add_column("applications", sa.Column("fee_handled_by", sa.String(120), nullable=True))
    op.add_column("adjustments", sa.Column("penalty_for", sa.Date(), nullable=True))
    op.add_column("adjustments", sa.Column("resit_sheet_id", sa.Uuid(), nullable=True))
    op.add_column("businesses", sa.Column("max_resits", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("mark_sheets", sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE mark_sheets SET attempt = 1 WHERE kind = 'resit'")
    op.drop_constraint("uq_mark_sheets_period_module_kind", "mark_sheets", type_="unique")
    op.create_unique_constraint("uq_mark_sheets_period_module_kind_attempt", "mark_sheets",
                                ["period_id", "module_id", "kind", "attempt"])
    op.create_foreign_key("fk_adjustments_resit_sheet_id_mark_sheets", "adjustments", "mark_sheets", ["resit_sheet_id"], ["id"],
                          ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_adjustments_resit_sheet_id_mark_sheets", "adjustments", type_="foreignkey")
    op.execute("DELETE FROM marks WHERE sheet_id IN (SELECT id FROM mark_sheets WHERE attempt > 1)")
    op.execute("DELETE FROM mark_sheets WHERE attempt > 1")
    op.drop_constraint("uq_mark_sheets_period_module_kind_attempt", "mark_sheets", type_="unique")
    op.create_unique_constraint("uq_mark_sheets_period_module_kind", "mark_sheets", ["period_id", "module_id", "kind"])
    op.drop_column("mark_sheets", "attempt")
    op.drop_column("businesses", "max_resits")
    for table, column in (("adjustments", "resit_sheet_id"), ("adjustments", "penalty_for"), ("applications", "fee_handled_by"),
                          ("applications", "fee_paid_on"), ("applications", "fee_reference"), ("applications", "fee_status"),
                          ("applications", "fee"), ("intakes", "application_fee"), ("businesses", "resit_fee"),
                          ("businesses", "late_grace_days"), ("businesses", "late_penalty_value"),
                          ("businesses", "late_penalty_kind"), ("businesses", "payment_instructions")):
        op.drop_column(table, column)
