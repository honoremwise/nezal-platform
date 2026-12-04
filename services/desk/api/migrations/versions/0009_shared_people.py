"""People shared from Nezal HR: a payee made from an employee remembers which one (linked = "hr:<employee id>").

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("suppliers", sa.Column("linked", sa.String(60), nullable=True))
    op.create_index("ix_suppliers_linked", "suppliers", ["linked"])


def downgrade() -> None:
    op.drop_index("ix_suppliers_linked", "suppliers")
    op.drop_column("suppliers", "linked")
