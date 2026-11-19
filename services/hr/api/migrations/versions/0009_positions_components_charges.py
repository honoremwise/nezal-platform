"""Positions (unit, level, index, index value) with their salary components; salary components that
apply to everyone or only where assigned, contributions taken before CBHI, transport-like earnings;
a register of charges recorded for people before the pay run.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("positions", "position_items", "employee_charges")


def _fk(table, column, target, ondelete):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.add_column("pay_items", sa.Column("social_base", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("pay_items", sa.Column("deduction_type", sa.String(12), nullable=False, server_default="withholding"))
    op.add_column("pay_items", sa.Column("applies_to", sa.String(8), nullable=False, server_default="everyone"))
    op.create_check_constraint("ck_pay_items_deduction_type_known", "pay_items", "deduction_type IN ('contribution', 'withholding')")
    op.create_check_constraint("ck_pay_items_applies_to_known", "pay_items", "applies_to IN ('everyone', 'assigned')")

    op.create_table(
        "positions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("pay_group_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("level", sa.String(20), nullable=True),
        sa.Column("index", sa.Integer(), nullable=True),
        sa.Column("index_value", sa.Integer(), nullable=True),
        sa.Column("base_salary", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("positions", "org_id", "businesses", "CASCADE"),
        _fk("positions", "pay_group_id", "pay_groups", "RESTRICT"),
        _fk("positions", "department_id", "departments", "SET NULL"),
        sa.UniqueConstraint("org_id", "name", "department_id", name="uq_positions_org_name_department"),
        sa.PrimaryKeyConstraint("id", name="pk_positions"),
    )
    op.create_table(
        "position_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("position_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(13), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("rate", sa.String(10), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("position_items", "org_id", "businesses", "CASCADE"),
        _fk("position_items", "position_id", "positions", "CASCADE"),
        _fk("position_items", "item_id", "pay_items", "CASCADE"),
        sa.UniqueConstraint("position_id", "item_id", name="uq_position_items_position_item"),
        sa.CheckConstraint("method IN ('fixed', 'percent_basic', 'percent_gross')", name="ck_position_items_method_known"),
        sa.CheckConstraint("amount >= 0", name="ck_position_items_amount_not_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_position_items"),
    )
    op.create_table(
        "employee_charges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("start_month", sa.Date(), nullable=False),
        sa.Column("end_month", sa.Date(), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("employee_charges", "org_id", "businesses", "CASCADE"),
        _fk("employee_charges", "employee_id", "employees", "CASCADE"),
        _fk("employee_charges", "item_id", "pay_items", "RESTRICT"),
        sa.CheckConstraint("amount > 0", name="ck_employee_charges_amount_positive"),
        sa.CheckConstraint("EXTRACT(DAY FROM start_month) = 1 AND (end_month IS NULL OR EXTRACT(DAY FROM end_month) = 1)",
                           name="ck_employee_charges_months_first_day"),
        sa.CheckConstraint("end_month IS NULL OR end_month >= start_month", name="ck_employee_charges_months_in_order"),
        sa.PrimaryKeyConstraint("id", name="pk_employee_charges"),
    )
    for table, columns in (("positions", ("pay_group_id", "department_id")), ("position_items", ("position_id", "item_id")),
                           ("employee_charges", ("employee_id", "item_id", "start_month"))):
        for column in columns:
            op.create_index(f"ix_{table}_{column}", table, [column])
    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")

    op.add_column("payslips", sa.Column("position_id", sa.Uuid(), nullable=True))
    op.add_column("payslips", sa.Column("position_name", sa.String(80), nullable=True))
    op.add_column("payslips", sa.Column("level", sa.String(20), nullable=True))
    op.add_column("payslips", sa.Column("grade_index", sa.Integer(), nullable=True))
    op.add_column("payslips", sa.Column("index_value", sa.Integer(), nullable=True))
    op.add_column("payslips", sa.Column("unit", sa.String(80), nullable=True))
    op.add_column("contracts", sa.Column("position_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_contracts_position_id_positions", "contracts", "positions", ["position_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_contracts_position_id", "contracts", ["position_id"])


def downgrade() -> None:
    op.drop_index("ix_contracts_position_id", "contracts")
    op.drop_constraint("fk_contracts_position_id_positions", "contracts", type_="foreignkey")
    op.drop_column("contracts", "position_id")
    for column in ("unit", "index_value", "grade_index", "level", "position_name", "position_id"):
        op.drop_column("payslips", column)
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    op.drop_constraint("ck_pay_items_applies_to_known", "pay_items", type_="check")
    op.drop_constraint("ck_pay_items_deduction_type_known", "pay_items", type_="check")
    for column in ("applies_to", "deduction_type", "social_base"):
        op.drop_column("pay_items", column)
