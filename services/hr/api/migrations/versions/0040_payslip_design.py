"""How a company's payslips look: logo, colour, company details, footer and signature.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("businesses", sa.Column("payslip_design", JSONB(), server_default="{}", nullable=False))
    op.add_column("businesses", sa.Column("payslip_logo", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("businesses", "payslip_logo")
    op.drop_column("businesses", "payslip_design")
