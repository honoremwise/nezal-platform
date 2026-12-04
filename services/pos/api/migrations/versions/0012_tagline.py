"""The "Nezal POS" line at the bottom of documents: whether the company pays (may hide it) and whether it hid it.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("plan_paid", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("businesses", sa.Column("hide_tagline", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column("businesses", "hide_tagline")
    op.drop_column("businesses", "plan_paid")
