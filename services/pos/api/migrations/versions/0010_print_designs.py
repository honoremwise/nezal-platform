"""How receipts and A4 invoices look, designed by each business, and the logo printed on them.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("print_designs", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("businesses", sa.Column("logo", sa.LargeBinary(), nullable=True))
    op.add_column("businesses", sa.Column("logo_type", sa.String(10), nullable=True))
    op.add_column("businesses", sa.Column("logo_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    for column in ("logo_version", "logo_type", "logo", "print_designs"):
        op.drop_column("businesses", column)
