"""Trust: HR roles, change history, access log, two people for money (payroll approval, payment details).

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _secure(table: str) -> None:
    op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def upgrade() -> None:
    op.create_table(
        "hr_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", sa.String(15), nullable=False),
        sa.Column("department_ids", JSONB(), nullable=False, server_default="[]"),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_hr_roles_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "email", name="uq_hr_roles_org_email"),
        sa.CheckConstraint("role IN ('admin', 'payroll', 'hr', 'auditor', 'department_head')", name="ck_hr_roles_role_known"),
        sa.PrimaryKeyConstraint("id", name="pk_hr_roles"),
    )
    _secure("hr_roles")
    op.create_table(
        "change_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("entity", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("changes", JSONB(), nullable=False),
        sa.Column("label", sa.String(200), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("user_email", sa.String(254), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_change_log_org_id_businesses", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_change_log"),
    )
    op.create_index("ix_change_log_entity_id", "change_log", ["entity_id"])
    op.create_index("ix_change_log_employee_id", "change_log", ["employee_id"])
    op.create_index("ix_change_log_created_at", "change_log", ["created_at"])
    _secure("change_log")
    op.create_table(
        "access_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("what", sa.String(40), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("user_email", sa.String(254), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_access_log_org_id_businesses", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_access_log"),
    )
    op.create_index("ix_access_log_employee_id", "access_log", ["employee_id"])
    op.create_index("ix_access_log_created_at", "access_log", ["created_at"])
    _secure("access_log")
    op.add_column("businesses", sa.Column("two_person_payroll", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("businesses", sa.Column("confirm_payment_changes", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("payroll_runs", sa.Column("prepared_by_id", sa.String(64), nullable=True))
    op.add_column("employees", sa.Column("pending_payment", JSONB(), nullable=True))
    op.add_column("employees", sa.Column("pending_payment_by", sa.String(120), nullable=True))
    op.add_column("employees", sa.Column("pending_payment_by_id", sa.String(64), nullable=True))
    op.add_column("employees", sa.Column("pending_payment_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for column in ("pending_payment_at", "pending_payment_by_id", "pending_payment_by", "pending_payment"):
        op.drop_column("employees", column)
    op.drop_column("payroll_runs", "prepared_by_id")
    op.drop_column("businesses", "confirm_payment_changes")
    op.drop_column("businesses", "two_person_payroll")
    for table in ("access_log", "change_log", "hr_roles"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
