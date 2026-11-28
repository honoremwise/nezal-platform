"""Gate attendance: when the working day starts, and after how many minutes an arrival is late.

Revision ID: 0034
Revises: 0033
Create Date: 2026-11-29
"""
import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("work_starts", sa.Time(), nullable=False, server_default="08:00"))
    op.add_column("businesses", sa.Column("late_after_minutes", sa.Integer(), nullable=False, server_default="15"))


def downgrade() -> None:
    op.drop_column("businesses", "late_after_minutes")
    op.drop_column("businesses", "work_starts")
