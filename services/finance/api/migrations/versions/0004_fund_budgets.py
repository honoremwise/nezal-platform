"""Spending budgets of the sources of funds of Nezal Service Desk, shared with the books (changed from either side).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "fund_budgets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("linked", sa.String(60), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("budget", sa.BigInteger(), nullable=True),
        sa.Column("spent", sa.BigInteger(), nullable=False),
        sa.Column("committed", sa.BigInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_fund_budgets"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_fund_budgets_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_fund_budgets_account_id_accounts", ondelete="SET NULL"),
        sa.UniqueConstraint("org_id", "linked", name="uq_fund_budgets_org_linked"),
    )
    op.create_index("ix_fund_budgets_org_id", "fund_budgets", ["org_id"])
    op.execute("ALTER TABLE fund_budgets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE fund_budgets FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON fund_budgets USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON fund_budgets TO finance_app")


def downgrade() -> None:
    op.drop_table("fund_budgets")
