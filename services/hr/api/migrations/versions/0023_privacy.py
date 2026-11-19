"""Personal data: how long former staff are kept before their identity is erased, and when it was.

Revision ID: 0023
Revises: 0022
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("retention_years", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_businesses_retention_range", "businesses",
                               "retention_years IS NULL OR (retention_years >= 1 AND retention_years <= 50)")
    op.add_column("employees", sa.Column("anonymised_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("employees", "anonymised_at")
    op.drop_constraint("ck_businesses_retention_range", "businesses", type_="check")
    op.drop_column("businesses", "retention_years")
