"""Profile pictures on employee records.

Revision ID: 0026
Revises: 0025
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("employees", sa.Column("photo", sa.LargeBinary(), nullable=True))
    op.add_column("employees", sa.Column("photo_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("employees", "photo_at")
    op.drop_column("employees", "photo")
