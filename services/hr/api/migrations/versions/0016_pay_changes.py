"""Pay changes (raises, promotions...) approved step by step, and the company's approval steps.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _secure(table: str) -> None:
    op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def upgrade() -> None:
    op.add_column("businesses", sa.Column("pay_change_steps", JSONB(), nullable=False, server_default='["manager", "hr"]'))
    op.create_table(
        "pay_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(14), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("pay_basis", sa.String(6), nullable=False),
        sa.Column("current_salary", sa.Integer(), nullable=False),
        sa.Column("new_salary", sa.Integer(), nullable=False),
        sa.Column("current_title", sa.String(80), nullable=True),
        sa.Column("new_title", sa.String(80), nullable=True),
        sa.Column("new_position_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("steps", JSONB(), nullable=False),
        sa.Column("step", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("requested_by", sa.String(120), nullable=False),
        sa.Column("requested_by_id", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_pay_changes_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_pay_changes_employee_id_employees", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["new_position_id"], ["positions.id"], name="fk_pay_changes_new_position_id_positions", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["contract_id"], ["contracts.id"], name="fk_pay_changes_contract_id_contracts", ondelete="SET NULL"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name="ck_pay_changes_status_known"),
        sa.CheckConstraint("reason IN ('merit', 'promotion', 'cost_of_living', 'market', 'correction', 'other')", name="ck_pay_changes_reason_known"),
        sa.CheckConstraint("new_salary >= 0", name="ck_pay_changes_new_salary_not_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_pay_changes"),
    )
    op.create_index("ix_pay_changes_employee_id", "pay_changes", ["employee_id"])
    op.create_index("ix_pay_changes_status", "pay_changes", ["status"])
    _secure("pay_changes")
    op.create_table(
        "pay_change_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("change_id", sa.Uuid(), nullable=False),
        sa.Column("step", sa.String(7), nullable=False),
        sa.Column("decision", sa.String(8), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_pay_change_steps_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["change_id"], ["pay_changes.id"], name="fk_pay_change_steps_change_id_pay_changes", ondelete="CASCADE"),
        sa.CheckConstraint("decision IN ('approved', 'rejected')", name="ck_pay_change_steps_decision_known"),
        sa.PrimaryKeyConstraint("id", name="pk_pay_change_steps"),
    )
    op.create_index("ix_pay_change_steps_change_id", "pay_change_steps", ["change_id"])
    _secure("pay_change_steps")


def downgrade() -> None:
    for table in ("pay_change_steps", "pay_changes"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    op.drop_column("businesses", "pay_change_steps")
