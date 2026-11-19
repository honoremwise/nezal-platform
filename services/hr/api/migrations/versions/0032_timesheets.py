"""Timesheets for people paid by the hour: weekly hours from attendance, approved before payroll pays them;
the unpaid break the company takes off a day's clocked time.

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column("businesses", sa.Column("break_minutes", sa.Integer(), nullable=False, server_default="60"))
    op.create_table(
        "timesheets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("days", JSONB(), nullable=False, server_default="[]"),
        sa.Column("total_minutes", sa.Integer(), nullable=False),
        sa.Column("regular_minutes", sa.Integer(), nullable=False),
        sa.Column("overtime_minutes", sa.Integer(), nullable=False),
        sa.Column("weekly_limit", sa.Integer(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(120), nullable=True),
        sa.Column("approved_by_id", sa.String(64), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_back", sa.String(500), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('open', 'submitted', 'approved')", name="ck_timesheets_status_known"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_timesheets_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_timesheets_employee_id_employees", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_timesheets"),
        sa.UniqueConstraint("employee_id", "week_start", name="uq_timesheets_employee_week"),
    )
    for column in ("org_id", "employee_id", "week_start", "status"):
        op.create_index(f"ix_timesheets_{column}", "timesheets", [column])
    op.execute("ALTER TABLE timesheets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE timesheets FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON timesheets USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON timesheets TO hr_app")


def downgrade() -> None:
    op.drop_table("timesheets")
    op.drop_column("businesses", "break_minutes")
