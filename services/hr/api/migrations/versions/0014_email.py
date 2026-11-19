"""Email notices and reminders: the company's choice (on/off, HR's address) and a log of what was sent.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column("businesses", sa.Column("emails_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("businesses", sa.Column("hr_email", sa.String(254), nullable=True))
    # The daily reminders list every company as the table owner; the app (hr_app) still sees only its own.
    op.execute("CREATE POLICY owner_lists ON businesses FOR SELECT USING (current_user <> 'hr_app')")
    op.create_table(
        "email_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("to", sa.String(254), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_email_log_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),
        sa.PrimaryKeyConstraint("id", name="pk_email_log"),
    )
    op.create_index("ix_email_log_org_id", "email_log", ["org_id"])
    op.create_index("ix_email_log_created_at", "email_log", ["created_at"])
    op.execute("ALTER TABLE email_log ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE email_log FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON email_log USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS business_own ON email_log")
    op.drop_table("email_log")
    op.execute("DROP POLICY IF EXISTS owner_lists ON businesses")
    op.drop_column("businesses", "hr_email")
    op.drop_column("businesses", "emails_enabled")
