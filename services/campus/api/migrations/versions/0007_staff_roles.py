"""Admissions and finance offices: staff the registrar's office names for them.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "staff_roles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("office", sa.String(12), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_staff_roles"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_staff_roles_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "email", "office", name="uq_staff_roles_org_email_office"),
        sa.CheckConstraint("office IN ('admissions', 'finance')", name="ck_staff_roles_office_known"),
    )
    op.create_index("ix_staff_roles_org_id", "staff_roles", ["org_id"])
    op.create_index("ix_staff_roles_email", "staff_roles", ["email"])
    op.execute("ALTER TABLE staff_roles ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE staff_roles FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON staff_roles USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON staff_roles TO campus_app")


def downgrade() -> None:
    op.drop_table("staff_roles")
