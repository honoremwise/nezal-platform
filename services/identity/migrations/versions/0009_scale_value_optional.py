"""A salary scale's index value is only a suggestion: each company sets the one it pays.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-19
"""
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("salary_scales", "index_value", nullable=True)


def downgrade() -> None:
    op.execute("UPDATE salary_scales SET index_value = 1 WHERE index_value IS NULL")
    op.alter_column("salary_scales", "index_value", nullable=False)
