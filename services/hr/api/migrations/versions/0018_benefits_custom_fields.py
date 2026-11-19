"""Benefits (plans and who is in them) and the company's own fields on employee records.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _secure(table: str) -> None:
    op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def upgrade() -> None:
    op.add_column("employees", sa.Column("custom_fields", JSONB(), nullable=False, server_default="{}"))
    op.create_table(
        "benefit_plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("pay_group_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(9), nullable=False),
        sa.Column("provider", sa.String(120), nullable=True),
        sa.Column("description", sa.String(2000), nullable=True),
        sa.Column("employee_cost", sa.Integer(), nullable=False),
        sa.Column("employer_cost", sa.Integer(), nullable=False),
        sa.Column("dependant_cost", sa.Integer(), nullable=False),
        sa.Column("deduct_in_payroll", sa.Boolean(), nullable=False),
        sa.Column("pre_tax", sa.Boolean(), nullable=False),
        sa.Column("deduction_type", sa.String(12), nullable=False),
        sa.Column("open_to_requests", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_benefit_plans_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pay_group_id"], ["pay_groups.id"], name="fk_benefit_plans_pay_group_id_pay_groups", ondelete="RESTRICT"),
        sa.UniqueConstraint("org_id", "name", name="uq_benefit_plans_org_name"),
        sa.CheckConstraint("kind IN ('health', 'life', 'pension', 'transport', 'meal', 'education', 'other')", name="ck_benefit_plans_kind_known"),
        sa.CheckConstraint("employee_cost >= 0 AND employer_cost >= 0 AND dependant_cost >= 0", name="ck_benefit_plans_costs_not_negative"),
        sa.CheckConstraint("deduction_type IN ('contribution', 'withholding')", name="ck_benefit_plans_deduction_type_known"),
        sa.PrimaryKeyConstraint("id", name="pk_benefit_plans"),
    )
    op.create_index("ix_benefit_plans_pay_group_id", "benefit_plans", ["pay_group_id"])
    _secure("benefit_plans")
    op.create_table(
        "benefit_enrollments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("dependants", sa.Integer(), nullable=False),
        sa.Column("dependant_names", sa.String(500), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_benefit_enrollments_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["benefit_plans.id"], name="fk_benefit_enrollments_plan_id_benefit_plans", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_benefit_enrollments_employee_id_employees", ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('requested', 'active', 'ended', 'declined')", name="ck_benefit_enrollments_status_known"),
        sa.CheckConstraint("dependants >= 0 AND dependants <= 20", name="ck_benefit_enrollments_dependants_range"),
        sa.CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_benefit_enrollments_dates_in_order"),
        sa.PrimaryKeyConstraint("id", name="pk_benefit_enrollments"),
    )
    op.create_index("ix_benefit_enrollments_plan_id", "benefit_enrollments", ["plan_id"])
    op.create_index("ix_benefit_enrollments_employee_id", "benefit_enrollments", ["employee_id"])
    _secure("benefit_enrollments")
    op.create_table(
        "custom_fields",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(6), nullable=False),
        sa.Column("options", JSONB(), nullable=False),
        sa.Column("section", sa.String(9), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("visible_to_employee", sa.Boolean(), nullable=False),
        sa.Column("editable_by_employee", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_custom_fields_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "label", name="uq_custom_fields_org_label"),
        sa.CheckConstraint("kind IN ('text', 'number', 'date', 'choice', 'yes_no')", name="ck_custom_fields_kind_known"),
        sa.CheckConstraint("section IN ('personal', 'job', 'emergency', 'other')", name="ck_custom_fields_section_known"),
        sa.PrimaryKeyConstraint("id", name="pk_custom_fields"),
    )
    _secure("custom_fields")


def downgrade() -> None:
    for table in ("custom_fields", "benefit_enrollments", "benefit_plans"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    op.drop_column("employees", "custom_fields")
