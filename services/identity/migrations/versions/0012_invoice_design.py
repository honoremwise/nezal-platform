"""How Nezal's invoices to companies look (designed by super admins), Nezal's logo on them, and each
company's TIN and billing address for "Bill to".

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("tin", sa.String(20), nullable=True))
    op.add_column("organizations", sa.Column("billing_address", sa.String(300), nullable=True))
    op.create_table(
        "invoice_design",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("design", JSONB(), nullable=False),
        sa.Column("logo", sa.LargeBinary(), nullable=True),
        sa.Column("logo_type", sa.String(10), nullable=True),
        sa.Column("logo_version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_invoice_design"),
        sa.ForeignKeyConstraint(["updated_by_id"], ["users.id"], name="fk_invoice_design_updated_by_id_users",
                                ondelete="SET NULL"),
        sa.CheckConstraint("id = 1", name="ck_invoice_design_single_row"),
    )


def downgrade() -> None:
    op.drop_table("invoice_design")
    op.drop_column("organizations", "billing_address")
    op.drop_column("organizations", "tin")
