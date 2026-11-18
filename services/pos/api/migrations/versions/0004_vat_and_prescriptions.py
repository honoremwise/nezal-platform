"""Prices before or after VAT, prescription-only products, and category defaults for both.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("price_includes_vat", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("products", sa.Column("needs_prescription", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("categories", sa.Column("vat_class", sa.String(1), nullable=True))
    op.add_column("categories", sa.Column("needs_prescription", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_check_constraint("ck_categories_vat_class_known", "categories",
                               "vat_class IS NULL OR vat_class IN ('A', 'B', 'C', 'D')")


def downgrade() -> None:
    op.drop_constraint("ck_categories_vat_class_known", "categories", type_="check")
    op.drop_column("categories", "needs_prescription")
    op.drop_column("categories", "vat_class")
    op.drop_column("products", "needs_prescription")
    op.drop_column("products", "price_includes_vat")
