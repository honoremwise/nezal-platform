"""Universities as a kind of organization (for Nezal Campus).

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-29
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_organizations_business_type_known", "organizations", type_="check")
    op.create_check_constraint("ck_organizations_business_type_known", "organizations",
                               "business_type IN ('pharmacy', 'supermarket', 'restaurant', 'university', 'other')")


def downgrade() -> None:
    op.drop_constraint("ck_organizations_business_type_known", "organizations", type_="check")
    op.create_check_constraint("ck_organizations_business_type_known", "organizations",
                               "business_type IN ('pharmacy', 'supermarket', 'restaurant', 'other')")
