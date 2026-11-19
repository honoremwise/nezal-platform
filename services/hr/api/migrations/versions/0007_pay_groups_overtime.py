"""Several payrolls per business (Rwanda, USA...) with their own currency, rules and pay frequency;
hourly pay; US Form W-4 details; overtime recorded by hand; payslips listed line by line.

Every business gets a "Rwanda payroll" group holding its people and its earlier payroll months.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("pay_groups", "overtime")
TOUCHED = ("businesses", "pay_groups", "employees", "payroll_runs", "payslips")


def _owner_sees_all(on: bool) -> None:
    """Row-level security is forced even on the tables' owner; lift it while existing rows are copied."""
    for table in TOUCHED:
        op.execute(f"ALTER TABLE {table} {'NO FORCE' if on else 'FORCE'} ROW LEVEL SECURITY")


def upgrade() -> None:
    op.create_table(
        "pay_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("frequency", sa.String(11), nullable=False),
        sa.Column("anchor", sa.Date(), nullable=True),
        sa.Column("weekly_hours", sa.Integer(), nullable=False),
        sa.Column("overtime_multiplier", sa.String(6), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_pay_groups_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "name", name="uq_pay_groups_org_name"),
        sa.CheckConstraint("country IN ('RW', 'US')", name="ck_pay_groups_country_known"),
        sa.CheckConstraint("frequency IN ('monthly', 'semimonthly', 'biweekly', 'weekly')", name="ck_pay_groups_frequency_known"),
        sa.CheckConstraint("weekly_hours > 0 AND weekly_hours <= 84", name="ck_pay_groups_weekly_hours_range"),
        sa.PrimaryKeyConstraint("id", name="pk_pay_groups"),
    )
    op.create_table(
        "overtime",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("hours", sa.Integer(), nullable=False),
        sa.Column("compensation", sa.String(8), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_overtime_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_overtime_employee_id_employees", ondelete="CASCADE"),
        sa.CheckConstraint("hours > 0 AND hours <= 2400", name="ck_overtime_hours_range"),
        sa.CheckConstraint("compensation IN ('pay', 'time_off')", name="ck_overtime_compensation_known"),
        sa.PrimaryKeyConstraint("id", name="pk_overtime"),
    )
    op.create_index("ix_overtime_employee_id", "overtime", ["employee_id"])
    op.create_index("ix_overtime_day", "overtime", ["day"])
    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    _owner_sees_all(True)
    op.execute("""
        INSERT INTO pay_groups (id, org_id, name, country, currency, frequency, weekly_hours, overtime_multiplier, is_active, created_at)
        SELECT gen_random_uuid(), id, 'Rwanda payroll', 'RW', 'RWF', 'monthly', 40, '1', true, now() FROM businesses
    """)

    # Employees
    op.add_column("employees", sa.Column("pay_group_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_employees_pay_group_id_pay_groups", "employees", "pay_groups", ["pay_group_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_employees_pay_group_id", "employees", ["pay_group_id"])
    op.add_column("employees", sa.Column("overtime_eligible", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("employees", sa.Column("w4_filing_status", sa.String(7), nullable=True))
    op.add_column("employees", sa.Column("w4_step2", sa.Boolean(), nullable=False, server_default=sa.false()))
    for column in ("w4_credits", "w4_other_income", "w4_deductions", "w4_extra"):
        op.add_column("employees", sa.Column(column, sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint("ck_employees_w4_status_known", "employees",
                               "w4_filing_status IS NULL OR w4_filing_status IN ('single', 'married', 'head')")
    op.execute("UPDATE employees e SET pay_group_id = g.id FROM pay_groups g WHERE g.org_id = e.org_id")

    # Contracts
    op.add_column("contracts", sa.Column("pay_basis", sa.String(6), nullable=False, server_default="salary"))
    op.add_column("contracts", sa.Column("hourly_rate", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_contracts_pay_basis_known", "contracts", "pay_basis IN ('salary', 'hourly')")
    op.create_check_constraint("ck_contracts_hourly_rate_set", "contracts", "pay_basis = 'salary' OR hourly_rate > 0")

    # Payroll runs: one per pay group and period instead of one per business and month
    op.add_column("payroll_runs", sa.Column("pay_group_id", sa.Uuid(), nullable=True))
    op.add_column("payroll_runs", sa.Column("period_start", sa.Date(), nullable=True))
    op.add_column("payroll_runs", sa.Column("period_end", sa.Date(), nullable=True))
    op.execute("""
        UPDATE payroll_runs r SET pay_group_id = g.id, period_start = r.month,
               period_end = (r.month + interval '1 month' - interval '1 day')::date
        FROM pay_groups g WHERE g.org_id = r.org_id
    """)
    for column in ("pay_group_id", "period_start", "period_end"):
        op.alter_column("payroll_runs", column, nullable=False)
    op.create_foreign_key("fk_payroll_runs_pay_group_id_pay_groups", "payroll_runs", "pay_groups", ["pay_group_id"], ["id"], ondelete="RESTRICT")
    op.create_index("ix_payroll_runs_pay_group_id", "payroll_runs", ["pay_group_id"])
    op.drop_constraint("uq_payroll_runs_org_month", "payroll_runs", type_="unique")
    op.drop_constraint("ck_payroll_runs_first_of_month", "payroll_runs", type_="check")
    op.drop_column("payroll_runs", "month")
    op.create_unique_constraint("uq_payroll_runs_pay_group_period_start", "payroll_runs", ["pay_group_id", "period_start"])
    op.create_check_constraint("ck_payroll_runs_period_in_order", "payroll_runs", "period_end >= period_start")

    # Payslips: hours, overtime and every amount as a line
    op.add_column("payslips", sa.Column("pay_basis", sa.String(6), nullable=False, server_default="salary"))
    for column in ("hourly_rate", "regular_hours", "overtime_hours", "overtime_pay", "taxes_ee", "taxes_er"):
        op.add_column("payslips", sa.Column(column, sa.Integer(), nullable=False, server_default="0"))
    op.add_column("payslips", sa.Column("lines", sa.dialects.postgresql.JSONB(), nullable=False, server_default="[]"))
    op.execute("ALTER TABLE payslips DISABLE TRIGGER payslips_locked")  # approved months get their lines too
    op.execute("""
        UPDATE payslips SET
          taxes_ee = paye + pension_ee + maternity_ee + cbhi,
          taxes_er = pension_er + maternity_er + hazards_er,
          lines = jsonb_build_array(
            jsonb_build_object('code', 'basic', 'kind', 'earning', 'amount', basic),
            jsonb_build_object('code', 'transport', 'kind', 'earning', 'amount', transport),
            jsonb_build_object('code', 'housing', 'kind', 'earning', 'amount', housing),
            jsonb_build_object('code', 'other_allowances', 'kind', 'earning', 'amount', other_allowances),
            jsonb_build_object('code', 'paye', 'kind', 'tax', 'amount', paye),
            jsonb_build_object('code', 'pension', 'kind', 'tax', 'amount', pension_ee, 'rate', rates->>'pension_ee'),
            jsonb_build_object('code', 'maternity', 'kind', 'tax', 'amount', maternity_ee,
                               'rate', COALESCE(rates->>'maternity_ee', rates->>'maternity')),
            jsonb_build_object('code', 'cbhi', 'kind', 'tax', 'amount', cbhi, 'rate', rates->>'cbhi'),
            jsonb_build_object('code', 'other_deductions', 'kind', 'deduction', 'amount', other_deductions),
            jsonb_build_object('code', 'pension_er', 'kind', 'employer', 'amount', pension_er, 'rate', rates->>'pension_er'),
            jsonb_build_object('code', 'maternity_er', 'kind', 'employer', 'amount', maternity_er,
                               'rate', COALESCE(rates->>'maternity_er', rates->>'maternity')),
            jsonb_build_object('code', 'hazards', 'kind', 'employer', 'amount', hazards_er, 'rate', rates->>'hazards'))
    """)
    op.execute("ALTER TABLE payslips ENABLE TRIGGER payslips_locked")
    _owner_sees_all(False)


def downgrade() -> None:
    _owner_sees_all(True)
    op.execute("ALTER TABLE payslips DISABLE TRIGGER payslips_locked")
    op.execute("ALTER TABLE payroll_runs DISABLE TRIGGER payroll_runs_locked")
    # Only Rwanda's first group fits the old one-payroll-a-month shape.
    op.execute("""
        DELETE FROM payroll_runs r USING pay_groups g WHERE g.id = r.pay_group_id
          AND (g.country <> 'RW' OR g.frequency <> 'monthly' OR EXTRACT(DAY FROM r.period_start) <> 1
               OR g.id <> (SELECT g2.id FROM pay_groups g2 WHERE g2.org_id = g.org_id ORDER BY g2.created_at, g2.id LIMIT 1))
    """)
    op.execute("ALTER TABLE payroll_runs ENABLE TRIGGER payroll_runs_locked")
    op.execute("ALTER TABLE payslips ENABLE TRIGGER payslips_locked")
    for column in ("lines", "taxes_er", "taxes_ee", "overtime_pay", "overtime_hours", "regular_hours", "hourly_rate", "pay_basis"):
        op.drop_column("payslips", column)
    op.add_column("payroll_runs", sa.Column("month", sa.Date(), nullable=True))
    op.execute("UPDATE payroll_runs SET month = period_start")
    _owner_sees_all(False)
    op.alter_column("payroll_runs", "month", nullable=False)
    op.drop_constraint("ck_payroll_runs_period_in_order", "payroll_runs", type_="check")
    op.drop_constraint("uq_payroll_runs_pay_group_period_start", "payroll_runs", type_="unique")
    op.drop_constraint("fk_payroll_runs_pay_group_id_pay_groups", "payroll_runs", type_="foreignkey")
    op.drop_index("ix_payroll_runs_pay_group_id", "payroll_runs")
    for column in ("period_end", "period_start", "pay_group_id"):
        op.drop_column("payroll_runs", column)
    op.create_unique_constraint("uq_payroll_runs_org_month", "payroll_runs", ["org_id", "month"])
    op.create_check_constraint("ck_payroll_runs_first_of_month", "payroll_runs", "EXTRACT(DAY FROM month) = 1")

    op.drop_constraint("ck_contracts_hourly_rate_set", "contracts", type_="check")
    op.drop_constraint("ck_contracts_pay_basis_known", "contracts", type_="check")
    op.drop_column("contracts", "hourly_rate")
    op.drop_column("contracts", "pay_basis")

    op.drop_constraint("ck_employees_w4_status_known", "employees", type_="check")
    for column in ("w4_extra", "w4_deductions", "w4_other_income", "w4_credits", "w4_step2", "w4_filing_status",
                   "overtime_eligible"):
        op.drop_column("employees", column)
    op.drop_constraint("fk_employees_pay_group_id_pay_groups", "employees", type_="foreignkey")
    op.drop_index("ix_employees_pay_group_id", "employees")
    op.drop_column("employees", "pay_group_id")
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
