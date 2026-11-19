"""Businesses, departments, employees, contracts, leave, public holidays and attendance, with
row-level security.

The app works as the hr_app role (a role without login that the connecting user switches to).
Row-level security lets hr_app see and change only the rows of the business named in the
transaction setting app.org_id, so one business can never read another's data.

Revision ID: 0001
Revises:
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
TENANT = ("departments", "employees", "contracts", "leave_types", "holidays", "leave_requests", "attendance")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hr_app') THEN
                CREATE ROLE hr_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT hr_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("work_days", sa.String(13), nullable=False),
        sa.Column("annual_leave_days", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_businesses"),
        sa.UniqueConstraint("slug", name="uq_businesses_slug"),
        sa.CheckConstraint("annual_leave_days >= 0 AND annual_leave_days <= 60", name="ck_businesses_annual_leave_range"),
    )
    op.create_table(
        "departments",
        sa.Column("id", sa.Uuid(), nullable=False), *org("departments"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_departments"),
        sa.UniqueConstraint("org_id", "name", name="uq_departments_org_name"),
    )
    op.create_table(
        "employees",
        sa.Column("id", sa.Uuid(), nullable=False), *org("employees"),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("first_name", sa.String(80), nullable=False),
        sa.Column("last_name", sa.String(80), nullable=False),
        sa.Column("gender", sa.String(6), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("national_id", sa.String(16), nullable=True),
        sa.Column("rssb_number", sa.String(20), nullable=True),
        sa.Column("tin", sa.String(9), nullable=True),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("address", sa.String(200), nullable=True),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("job_title", sa.String(80), nullable=True),
        sa.Column("hire_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("left_on", sa.Date(), nullable=True),
        sa.Column("left_reason", sa.String(200), nullable=True),
        sa.Column("emergency_name", sa.String(120), nullable=True),
        sa.Column("emergency_phone", sa.String(32), nullable=True),
        sa.Column("bank_name", sa.String(80), nullable=True),
        sa.Column("bank_account", sa.String(40), nullable=True),
        sa.Column("momo_number", sa.String(32), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_employees"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], name="fk_employees_department_id_departments",
                                ondelete="SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_employees_org_number"),
        sa.UniqueConstraint("org_id", "national_id", name="uq_employees_org_national_id"),
        sa.CheckConstraint("gender IS NULL OR gender IN ('female', 'male')", name="ck_employees_gender_known"),
        sa.CheckConstraint("status IN ('active', 'left')", name="ck_employees_status_known"),
    )
    op.create_index("ix_employees_email", "employees", ["email"])
    op.create_index("ix_employees_department_id", "employees", ["department_id"])
    op.create_index("ix_employees_status", "employees", ["status"])
    op.create_table(
        "contracts",
        sa.Column("id", sa.Uuid(), nullable=False), *org("contracts"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("job_title", sa.String(80), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("probation_end", sa.Date(), nullable=True),
        sa.Column("gross_salary", sa.Integer(), nullable=False),
        sa.Column("hours_per_week", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_contracts"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_contracts_employee_id_employees",
                                ondelete="CASCADE"),
        sa.CheckConstraint("kind IN ('permanent', 'fixed_term', 'casual', 'internship')", name="ck_contracts_kind_known"),
        sa.CheckConstraint("end_date IS NULL OR end_date >= start_date", name="ck_contracts_dates_in_order"),
        sa.CheckConstraint("gross_salary >= 0", name="ck_contracts_salary_not_negative"),
        sa.CheckConstraint("hours_per_week > 0 AND hours_per_week <= 84", name="ck_contracts_hours_range"),
    )
    op.create_index("ix_contracts_employee_id", "contracts", ["employee_id"])
    op.create_table(
        "leave_types",
        sa.Column("id", sa.Uuid(), nullable=False), *org("leave_types"),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("days_per_year", sa.Integer(), nullable=True),
        sa.Column("is_annual", sa.Boolean(), nullable=False),
        sa.Column("paid", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_leave_types"),
        sa.UniqueConstraint("org_id", "name", name="uq_leave_types_org_name"),
        sa.CheckConstraint("days_per_year IS NULL OR days_per_year >= 0", name="ck_leave_types_days_not_negative"),
    )
    op.create_table(
        "holidays",
        sa.Column("id", sa.Uuid(), nullable=False), *org("holidays"),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_holidays"),
        sa.UniqueConstraint("org_id", "day", name="uq_holidays_org_day"),
    )
    op.create_table(
        "leave_requests",
        sa.Column("id", sa.Uuid(), nullable=False), *org("leave_requests"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("leave_type_id", sa.Uuid(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(300), nullable=True),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("requested_by_name", sa.String(120), nullable=False),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by_name", sa.String(120), nullable=True),
        sa.Column("decided_at", TZ, nullable=True),
        sa.Column("decision_note", sa.String(300), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_leave_requests"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_leave_requests_employee_id_employees",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["leave_type_id"], ["leave_types.id"], name="fk_leave_requests_leave_type_id_leave_types"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected', 'cancelled')", name="ck_leave_requests_status_known"),
        sa.CheckConstraint("end_date >= start_date", name="ck_leave_requests_dates_in_order"),
        sa.CheckConstraint("days >= 0", name="ck_leave_requests_days_not_negative"),
    )
    op.create_index("ix_leave_requests_employee_id", "leave_requests", ["employee_id"])
    op.create_index("ix_leave_requests_status", "leave_requests", ["status"])
    op.create_table(
        "attendance",
        sa.Column("id", sa.Uuid(), nullable=False), *org("attendance"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("check_in", sa.Time(), nullable=True),
        sa.Column("check_out", sa.Time(), nullable=True),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_attendance"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_attendance_employee_id_employees",
                                ondelete="CASCADE"),
        sa.UniqueConstraint("employee_id", "day", name="uq_attendance_employee_day"),
        sa.CheckConstraint("status IN ('present', 'late', 'half_day', 'absent', 'off')", name="ck_attendance_status_known"),
    )
    op.create_index("ix_attendance_day", "attendance", ["day"])

    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE businesses FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    op.execute("GRANT USAGE ON SCHEMA public TO hr_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO hr_app")
    op.execute("REVOKE ALL ON alembic_version FROM hr_app")
    op.execute("REVOKE DELETE ON employees, contracts, leave_requests FROM hr_app")  # kept as history
    op.execute("REVOKE UPDATE ON contracts FROM hr_app")
    op.execute("GRANT UPDATE (end_date) ON contracts TO hr_app")  # a new contract ends the old one
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO hr_app")


def downgrade() -> None:
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM hr_app")
    for table in ("attendance", "leave_requests", "holidays", "leave_types", "contracts", "employees", "departments",
                  "businesses"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
