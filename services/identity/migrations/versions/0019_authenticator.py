"""Authenticator apps: an optional second way to give the sign-in code.

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("totp_secret", sa.String(200), nullable=True))
    op.add_column("users", sa.Column("totp_added_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("totp_last_step", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("login_challenges", sa.Column("method", sa.String(8), nullable=False, server_default="email"))


def downgrade() -> None:
    op.drop_column("login_challenges", "method")
    op.drop_column("users", "totp_last_step")
    op.drop_column("users", "totp_added_at")
    op.drop_column("users", "totp_secret")
