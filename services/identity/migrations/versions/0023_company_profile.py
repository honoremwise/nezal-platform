"""The company profile, kept once in the Nezal account and shared with every application: phone, email and how to
pay the company (bank account, MoMo code), next to the name, TIN and address.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("phone", sa.String(30), nullable=True))
    op.add_column("organizations", sa.Column("email", sa.String(254), nullable=True))
    op.add_column("organizations", sa.Column("payment_details", sa.String(500), nullable=True))


def downgrade() -> None:
    op.drop_column("organizations", "payment_details")
    op.drop_column("organizations", "email")
    op.drop_column("organizations", "phone")
