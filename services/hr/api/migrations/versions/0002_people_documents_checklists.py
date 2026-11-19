"""Reporting lines, employee documents, onboarding and offboarding checklists and tasks.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("documents", "checklists", "checklist_items", "tasks")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.add_column("businesses", sa.Column("checklists_added", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("employees", sa.Column("manager_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_employees_manager_id_employees", "employees", "employees", ["manager_id"], ["id"],
                          ondelete="SET NULL")
    op.create_index("ix_employees_manager_id", "employees", ["manager_id"])

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False), *org("documents"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("filename", sa.String(160), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("shared_with_employee", sa.Boolean(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_documents_employee_id_employees", ondelete="CASCADE"),
        sa.CheckConstraint("kind IN ('contract', 'id', 'certificate', 'cv', 'other')", name="ck_documents_kind_known"),
        sa.CheckConstraint("size > 0 AND size <= 5000000", name="ck_documents_size_range"),
    )
    op.create_index("ix_documents_employee_id", "documents", ["employee_id"])
    op.create_table(
        "checklists",
        sa.Column("id", sa.Uuid(), nullable=False), *org("checklists"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_checklists"),
        sa.UniqueConstraint("org_id", "name", name="uq_checklists_org_name"),
        sa.CheckConstraint("kind IN ('onboarding', 'offboarding')", name="ck_checklists_kind_known"),
    )
    op.create_table(
        "checklist_items",
        sa.Column("id", sa.Uuid(), nullable=False), *org("checklist_items"),
        sa.Column("checklist_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("assignee", sa.String(8), nullable=False),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_checklist_items"),
        sa.ForeignKeyConstraint(["checklist_id"], ["checklists.id"], name="fk_checklist_items_checklist_id_checklists",
                                ondelete="CASCADE"),
        sa.CheckConstraint("assignee IN ('hr', 'manager', 'employee')", name="ck_checklist_items_assignee_known"),
    )
    op.create_index("ix_checklist_items_checklist_id", "checklist_items", ["checklist_id"])
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), nullable=False), *org("tasks"),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("assignee", sa.String(8), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("done_at", TZ, nullable=True),
        sa.Column("done_by", sa.String(120), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tasks"),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"], name="fk_tasks_employee_id_employees", ondelete="CASCADE"),
        sa.CheckConstraint("assignee IN ('hr', 'manager', 'employee')", name="ck_tasks_assignee_known"),
        sa.CheckConstraint("kind IN ('onboarding', 'offboarding', 'other')", name="ck_tasks_kind_known"),
    )
    op.create_index("ix_tasks_employee_id", "tasks", ["employee_id"])
    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )


def downgrade() -> None:
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    op.drop_index("ix_employees_manager_id", table_name="employees")
    op.drop_constraint("fk_employees_manager_id_employees", "employees", type_="foreignkey")
    op.drop_column("employees", "manager_id")
    op.drop_column("businesses", "checklists_added")
