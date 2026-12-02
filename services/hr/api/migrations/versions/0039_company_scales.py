"""Salary scales a company keeps for itself (levels and their index), beside the ones kept by Nezal.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "company_scales",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("levels", JSONB(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_company_scales_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "country", "name", name="uq_company_scales_org_country_name"),
        sa.PrimaryKeyConstraint("id", name="pk_company_scales"),
    )
    op.create_index("ix_company_scales_org_id", "company_scales", ["org_id"])
    op.execute("ALTER TABLE company_scales ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE company_scales FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON company_scales USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON company_scales TO hr_app")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS business_own ON company_scales")
    op.drop_table("company_scales")
