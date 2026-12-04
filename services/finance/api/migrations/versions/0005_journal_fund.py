"""A Service Desk payment's journal remembers its source of funds, so its money line can follow the account the
bookkeeper chooses for that source.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("journals", sa.Column("fund", sa.String(60), nullable=True))


def downgrade() -> None:
    op.drop_column("journals", "fund")
