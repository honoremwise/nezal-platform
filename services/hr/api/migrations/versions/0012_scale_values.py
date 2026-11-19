"""The index value each company pays on a platform salary scale.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "scale_values",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("scale_id", sa.String(36), nullable=False),
        sa.Column("index_value", sa.Integer(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_scale_values_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "scale_id", name="uq_scale_values_org_scale"),
        sa.CheckConstraint("index_value > 0", name="ck_scale_values_index_value_positive"),
        sa.PrimaryKeyConstraint("id", name="pk_scale_values"),
    )
    op.create_index("ix_scale_values_org_id", "scale_values", ["org_id"])
    op.execute("ALTER TABLE scale_values ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE scale_values FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON scale_values USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS business_own ON scale_values")
    op.drop_table("scale_values")
