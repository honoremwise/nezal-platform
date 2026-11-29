"""Job adverts, company news and the descriptions of courses, departments, goals, surveys and benefit plans keep
formatted text: wider columns.

Revision ID: 0035
Revises: 0034
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

COLUMNS = (("jobs", "description", 8000, False), ("announcements", "body", 5000, False), ("courses", "description", 1000, True),
           ("departments", "description", 500, True), ("goals", "description", 2000, True), ("surveys", "description", 1000, True),
           ("benefit_plans", "description", 2000, True))


def upgrade() -> None:
    for table, column, _, nullable in COLUMNS:
        op.alter_column(table, column, type_=sa.Text(), nullable=nullable)


def downgrade() -> None:
    for table, column, size, nullable in COLUMNS:
        op.alter_column(table, column, type_=sa.String(size), nullable=nullable,
                        postgresql_using=f"left({column}, {size})")
