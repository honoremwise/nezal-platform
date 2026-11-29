"""Students as members of a university: they open Campus only and are not billed.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-29
"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_memberships_role_known", "memberships", type_="check")
    op.create_check_constraint("ck_memberships_role_known", "memberships", "role IN ('owner', 'admin', 'member', 'student')")


def downgrade() -> None:
    op.execute("DELETE FROM memberships WHERE role = 'student'")
    op.drop_constraint("ck_memberships_role_known", "memberships", type_="check")
    op.create_check_constraint("ck_memberships_role_known", "memberships", "role IN ('owner', 'admin', 'member')")
