"""Payroll approvers by name: the people who check and submit the month's payroll (initiators), then the approval steps,
each a named role (e.g. Finance manager, CEO) with the people who may take it. Empty: approved by role, as before.

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("payroll_people", JSONB(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("businesses", "payroll_people")
