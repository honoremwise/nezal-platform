"""Bank and mobile money feeds: statement lines arriving by themselves.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "bank_feeds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("prefix", sa.String(12), nullable=False),
        sa.Column("secret_hash", sa.String(64), nullable=False),
        sa.Column("received", sa.Integer(), nullable=False),
        sa.Column("last_received_at", TZ, nullable=True),
        sa.Column("revoked_at", TZ, nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_bank_feeds"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_bank_feeds_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], name="fk_bank_feeds_account_id_accounts", ondelete="CASCADE"),
        sa.UniqueConstraint("prefix", name="uq_bank_feeds_prefix"),
    )
    op.create_index("ix_bank_feeds_org_id", "bank_feeds", ["org_id"])
    op.execute("ALTER TABLE bank_feeds ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE bank_feeds FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON bank_feeds USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON bank_feeds TO finance_app")


def downgrade() -> None:
    op.drop_table("bank_feeds")
