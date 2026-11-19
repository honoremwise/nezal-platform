"""Payment file layout and journal account codes, chosen by each company.

Revision ID: 0022
Revises: 0021
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("payment_file", JSONB(), nullable=False, server_default="{}"))
    op.add_column("businesses", sa.Column("journal_accounts", JSONB(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("businesses", "journal_accounts")
    op.drop_column("businesses", "payment_file")
