"""Benefit plans given to positions: everyone in the position is in the plan.

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("benefit_plans", sa.Column("position_ids", JSONB(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("benefit_plans", "position_ids")
