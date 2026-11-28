"""Messages written with the rich text editor are kept as cleaned formatted text (format html); others stay text.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("format", sa.String(4), nullable=False, server_default="text"))


def downgrade() -> None:
    op.drop_column("messages", "format")
