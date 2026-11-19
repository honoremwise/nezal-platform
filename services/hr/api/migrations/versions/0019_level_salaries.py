"""The company's planned salary for each level of a salary scale.

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("scale_values", "index_value", nullable=True)
    op.add_column("scale_values", sa.Column("level_salaries", JSONB(), nullable=False, server_default="{}"))
    op.add_column("positions", sa.Column("scale_salary", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("positions", "scale_salary")
    op.drop_column("scale_values", "level_salaries")
    op.execute("ALTER TABLE scale_values NO FORCE ROW LEVEL SECURITY")  # the owner must see every row here
    op.execute("DELETE FROM scale_values WHERE index_value IS NULL")
    op.execute("ALTER TABLE scale_values FORCE ROW LEVEL SECURITY")
    op.alter_column("scale_values", "index_value", nullable=False)
