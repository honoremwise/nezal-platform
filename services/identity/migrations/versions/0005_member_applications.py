"""Which applications each team member may open (owners: all of them).

People already in a team keep the applications their business has today, so nothing changes
for them until an owner or administrator says otherwise.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("memberships", sa.Column("applications", sa.String(300), nullable=False, server_default=""))
    op.add_column("invitations", sa.Column("applications", sa.String(300), nullable=False, server_default=""))
    op.execute("""
        UPDATE memberships m SET applications = COALESCE((
            SELECT string_agg(s.application_code, ',' ORDER BY s.application_code)
            FROM subscriptions s WHERE s.organization_id = m.organization_id), '')
        WHERE m.role <> 'owner'
    """)
    op.execute("""
        UPDATE invitations i SET applications = COALESCE((
            SELECT string_agg(s.application_code, ',' ORDER BY s.application_code)
            FROM subscriptions s WHERE s.organization_id = i.organization_id), '')
        WHERE i.accepted_at IS NULL AND i.revoked_at IS NULL AND i.role <> 'owner'
    """)


def downgrade() -> None:
    op.drop_column("invitations", "applications")
    op.drop_column("memberships", "applications")
