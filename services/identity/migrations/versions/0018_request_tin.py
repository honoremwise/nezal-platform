"""Access requests keep the organisation's taxpayer identification number (TIN).

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("access_requests", sa.Column("tin", sa.String(20), nullable=True))


def downgrade() -> None:
    op.drop_column("access_requests", "tin")
