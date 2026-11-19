"""Payroll: monthly runs and payslips (PAYE, RSSB pension, maternity, occupational hazards, CBHI).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("payroll_runs", "payslips")
AMOUNTS = ("contract_salary", "basic", "transport", "housing", "other_allowances", "other_deductions", "gross", "paye",
           "pension_ee", "pension_er", "maternity_ee", "maternity_er", "hazards_er", "cbhi", "net", "employer_cost")


def upgrade() -> None:
    op.create_table(
        "payroll_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_payroll_runs_org_id_businesses", ondelete="CASCADE"),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("approved_by", sa.String(120), nullable=True),
        sa.Column("approved_at", TZ, nullable=True),
        sa.Column("paid_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.UniqueConstraint("org_id", "month", name="uq_payroll_runs_org_month"),
        sa.CheckConstraint("status IN ('draft', 'approved', 'paid')", name="ck_payroll_runs_status_known"),
        sa.CheckConstraint("EXTRACT(DAY FROM month) = 1", name="ck_payroll_runs_first_of_month"),
        sa.PrimaryKeyConstraint("id", name="pk_payroll_runs"),
    )
    op.create_table(
        "payslips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_payslips_org_id_businesses", ondelete="CASCADE"),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["payroll_runs.id"], name="fk_payslips_run_id_payroll_runs", ondelete="CASCADE"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_payslips_employee_id_employees", ondelete="RESTRICT"),
        sa.Column("employee_name", sa.String(170), nullable=False),
        sa.Column("employee_code", sa.String(12), nullable=False),
        sa.Column("job_title", sa.String(80), nullable=True),
        sa.Column("days_paid", sa.Integer(), nullable=False),
        sa.Column("days_in_month", sa.Integer(), nullable=False),
        *[sa.Column(name, sa.Integer(), nullable=False) for name in AMOUNTS[:6]],
        sa.Column("deduction_note", sa.String(200), nullable=True),
        *[sa.Column(name, sa.Integer(), nullable=False) for name in AMOUNTS[6:]],
        sa.Column("rates", JSONB(), nullable=False),
        sa.UniqueConstraint("run_id", "employee_id", name="uq_payslips_run_employee"),
        sa.CheckConstraint("basic >= 0 AND transport >= 0 AND housing >= 0 AND other_allowances >= 0 "
                           "AND other_deductions >= 0", name="ck_payslips_amounts_not_negative"),
        sa.PrimaryKeyConstraint("id", name="pk_payslips"),
    )
    op.create_index("ix_payslips_run_id", "payslips", ["run_id"])
    op.create_index("ix_payslips_employee_id", "payslips", ["employee_id"])
    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    # Once a month is approved its payslips can no longer change or disappear, whatever the app does.
    op.execute("""
        CREATE FUNCTION payroll_locked() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_TABLE_NAME = 'payroll_runs' THEN
                IF OLD.status <> 'draft' THEN RAISE EXCEPTION 'payroll month is approved'; END IF;
            ELSIF (SELECT status FROM payroll_runs WHERE id = OLD.run_id) <> 'draft' THEN
                RAISE EXCEPTION 'payroll month is approved';
            END IF;
            RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
        END $$
    """)
    op.execute("CREATE TRIGGER payslips_locked BEFORE UPDATE OR DELETE ON payslips "
               "FOR EACH ROW EXECUTE FUNCTION payroll_locked()")
    op.execute("CREATE TRIGGER payroll_runs_locked BEFORE DELETE ON payroll_runs "
               "FOR EACH ROW EXECUTE FUNCTION payroll_locked()")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS payroll_runs_locked ON payroll_runs")
    op.execute("DROP TRIGGER IF EXISTS payslips_locked ON payslips")
    op.execute("DROP FUNCTION IF EXISTS payroll_locked()")
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
