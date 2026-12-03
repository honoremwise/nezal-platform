"""Light or dark: one choice per person for every Nezal application.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("theme", sa.String(5), nullable=False, server_default="light"))


def downgrade() -> None:
    op.drop_column("users", "theme")
