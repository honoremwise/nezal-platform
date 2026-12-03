"""Company groups: the companies a parent company's reports consolidate.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "group_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("member_id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_group_members"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_group_members_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "member_id", name="uq_group_members_org_member"),
    )
    op.create_index("ix_group_members_org_id", "group_members", ["org_id"])
    op.execute("ALTER TABLE group_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE group_members FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON group_members USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON group_members TO finance_app")


def downgrade() -> None:
    op.drop_table("group_members")
