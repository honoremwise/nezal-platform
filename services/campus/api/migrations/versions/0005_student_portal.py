"""Student portal: each student's own Nezal account, and whether students may register themselves.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("portal_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("businesses", sa.Column("self_registration", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("students", sa.Column("account_status", sa.String(10), nullable=True))
    op.add_column("students", sa.Column("account_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("students", "account_at")
    op.drop_column("students", "account_status")
    op.drop_column("businesses", "self_registration")
    op.drop_column("businesses", "portal_enabled")
