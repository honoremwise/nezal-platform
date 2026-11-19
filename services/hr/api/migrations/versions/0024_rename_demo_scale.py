"""Positions keep a copy of their salary scale's name: follow the platform's rename of the demo scale.

Revision ID: 0024
Revises: 0023
Create Date: 2026-11-19
"""
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE positions NO FORCE ROW LEVEL SECURITY")
    op.execute("UPDATE positions SET scale_name = 'Salary scale' WHERE scale_name = 'Demo scale (not official)'")
    op.execute("ALTER TABLE positions FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    pass  # only a name
