"""Company groups: a company's parent company, whose reports consolidate it.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("group_parent_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_organizations_group_parent_id_organizations", "organizations", "organizations", ["group_parent_id"],
                          ["id"], ondelete="SET NULL")


def downgrade() -> None:
    op.drop_constraint("fk_organizations_group_parent_id_organizations", "organizations", type_="foreignkey")
    op.drop_column("organizations", "group_parent_id")
