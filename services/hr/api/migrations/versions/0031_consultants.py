"""Consultants: a contract kind outside payroll, their tax status, and their monthly payments (with the
withholding tax on service fees kept back unless they file their own declarations).

Revision ID: 0031
Revises: 0030
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.drop_constraint("ck_contracts_kind_known", "contracts", type_="check")
    op.create_check_constraint("ck_contracts_kind_known", "contracts",
                               "kind IN ('permanent', 'fixed_term', 'casual', 'internship', 'consultant')")
    op.add_column("employees", sa.Column("declares_tax", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "consultant_payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("rate", sa.String(10), nullable=False),
        sa.Column("withheld", sa.Integer(), nullable=False),
        sa.Column("net", sa.Integer(), nullable=False),
        sa.Column("tin", sa.String(9), nullable=True),
        sa.Column("declares_tax", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("approvals", JSONB(), nullable=False, server_default="[]"),
        sa.Column("prepared_by", sa.String(120), nullable=False),
        sa.Column("prepared_by_id", sa.String(64), nullable=False),
        sa.Column("sent_back", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.CheckConstraint("status IN ('draft', 'approved', 'paid')", name="ck_consultant_payments_status_known"),
        sa.CheckConstraint("amount > 0", name="ck_consultant_payments_amount_positive"),
        sa.CheckConstraint("withheld >= 0 AND withheld <= amount", name="ck_consultant_payments_withheld_in_range"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_consultant_payments_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_consultant_payments_employee_id_employees",
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_consultant_payments"),
    )
    for column in ("org_id", "employee_id", "month", "status"):
        op.create_index(f"ix_consultant_payments_{column}", "consultant_payments", [column])
    op.execute("ALTER TABLE consultant_payments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE consultant_payments FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON consultant_payments USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON consultant_payments TO hr_app")


def downgrade() -> None:
    op.drop_table("consultant_payments")
    op.drop_column("employees", "declares_tax")
    op.drop_constraint("ck_contracts_kind_known", "contracts", type_="check")
    op.create_check_constraint("ck_contracts_kind_known", "contracts",
                               "kind IN ('permanent', 'fixed_term', 'casual', 'internship')")
