"""Each pay group's own charges: allowances, deductions and employer contributions (fixed or a share of pay).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "pay_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("pay_group_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(9), nullable=False),
        sa.Column("method", sa.String(13), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("rate", sa.String(10), nullable=False),
        sa.Column("taxable", sa.Boolean(), nullable=False),
        sa.Column("pre_tax", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_pay_items_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_group_id"], ["pay_groups.id"], name="fk_pay_items_pay_group_id_pay_groups", ondelete="CASCADE"),
        sa.CheckConstraint("kind IN ('earning', 'deduction', 'employer')", name="ck_pay_items_kind_known"),
        sa.CheckConstraint("method IN ('fixed', 'percent_basic', 'percent_gross')", name="ck_pay_items_method_known"),
        sa.CheckConstraint("kind <> 'earning' OR method <> 'percent_gross'", name="ck_pay_items_earning_not_on_gross"),
        sa.CheckConstraint("amount >= 0", name="ck_pay_items_amount_not_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_pay_items"),
    )
    op.create_index("ix_pay_items_org_id", "pay_items", ["org_id"])
    op.create_index("ix_pay_items_pay_group_id", "pay_items", ["pay_group_id"])
    op.execute("ALTER TABLE pay_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE pay_items FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON pay_items USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS business_own ON pay_items")
    op.drop_table("pay_items")
