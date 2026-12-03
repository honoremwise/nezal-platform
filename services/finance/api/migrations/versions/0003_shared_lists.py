"""Customers, vendors and products shared from the other applications: each remembers where it came from
(linked = "desk:<supplier id>", "pos:<customer id>", "pos:<product id>").

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("contacts", "items"):
        op.add_column(table, sa.Column("linked", sa.String(60), nullable=True))
        op.create_index(f"ix_{table}_linked", table, ["linked"])


def downgrade() -> None:
    for table in ("contacts", "items"):
        op.drop_index(f"ix_{table}_linked", table)
        op.drop_column(table, "linked")
