"""Paying approved payment requests: the payment made (date, reference, method) and requests that look like the same
payment; a yearly budget per funding account; new supplier payment details waiting for a second person; and the
audit history (who changed what).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column("tickets", sa.Column("payment", JSONB(), nullable=False, server_default="{}"))
    op.add_column("funding_accounts", sa.Column("budget", sa.BigInteger(), nullable=True))
    op.add_column("funding_accounts", sa.Column("budget_year", sa.Integer(), nullable=True))
    op.add_column("suppliers", sa.Column("pending", JSONB(), nullable=False, server_default="{}"))
    op.add_column("suppliers", sa.Column("pending_by", sa.String(254), nullable=True))
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("who_email", sa.String(254), nullable=False),
        sa.Column("who_name", sa.String(120), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target", sa.String(200), nullable=False),
        sa.Column("detail", JSONB(), nullable=False, server_default="{}"),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_audit_log_org_id_businesses", ondelete="CASCADE"),
    )
    op.create_index("ix_audit_log_org_id", "audit_log", ["org_id"])
    op.create_index("ix_audit_log_at", "audit_log", ["at"])
    op.execute("ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_log FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON audit_log USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT ON audit_log TO desk_app")


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_column("suppliers", "pending_by")
    op.drop_column("suppliers", "pending")
    op.drop_column("funding_accounts", "budget_year")
    op.drop_column("funding_accounts", "budget")
    op.drop_column("tickets", "payment")
