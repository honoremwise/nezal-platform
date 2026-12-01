"""Pay on a scale is the level's index x the company's index value again; a person can have their own index
value (an exception, set on their contract through an approved pay change).

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("contracts", sa.Column("index_value", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_contracts_index_value_positive", "contracts", "index_value IS NULL OR index_value > 0")
    op.add_column("pay_changes", sa.Column("current_index_value", sa.Integer(), nullable=True))
    op.add_column("pay_changes", sa.Column("new_index_value", sa.Integer(), nullable=True))
    op.create_check_constraint("ck_pay_changes_new_index_value_positive", "pay_changes",
                               "new_index_value IS NULL OR new_index_value > 0")


def downgrade() -> None:
    op.drop_constraint("ck_pay_changes_new_index_value_positive", "pay_changes", type_="check")
    op.drop_column("pay_changes", "new_index_value")
    op.drop_column("pay_changes", "current_index_value")
    op.drop_constraint("ck_contracts_index_value_positive", "contracts", type_="check")
    op.drop_column("contracts", "index_value")
