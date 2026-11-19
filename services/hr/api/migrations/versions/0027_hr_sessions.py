"""Sign-ins to Nezal HR, one per person and browser: online status, and owners can sign people out.

Revision ID: 0027
Revises: 0026
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "hr_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("device", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by", sa.String(120), nullable=True),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_hr_sessions_org_id_businesses", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_hr_sessions"),
    )
    op.create_index("ix_hr_sessions_org_id", "hr_sessions", ["org_id"])
    op.create_index("ix_hr_sessions_user_id", "hr_sessions", ["user_id"])
    op.create_index("ix_hr_sessions_last_seen", "hr_sessions", ["last_seen"])
    op.execute("ALTER TABLE hr_sessions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE hr_sessions FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON hr_sessions USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON hr_sessions TO hr_app")


def downgrade() -> None:
    op.drop_table("hr_sessions")
