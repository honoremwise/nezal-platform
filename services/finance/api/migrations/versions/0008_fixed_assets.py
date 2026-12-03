"""Fixed assets and their depreciation.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _fk(column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_fixed_assets_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    op.create_table(
        "fixed_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("tag", sa.String(40), nullable=True),
        sa.Column("asset_account_id", sa.Uuid(), nullable=False),
        sa.Column("expense_account_id", sa.Uuid(), nullable=False),
        sa.Column("accumulated_account_id", sa.Uuid(), nullable=False),
        sa.Column("booked_until", sa.Date(), nullable=True),
        sa.Column("disposed_on", sa.Date(), nullable=True),
        sa.Column("bought_on", sa.Date(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("cost", sa.BigInteger(), nullable=False),
        sa.Column("residual", sa.BigInteger(), nullable=False),
        sa.Column("life_months", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("rate", sa.Integer(), nullable=False),
        sa.Column("depreciated", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("disposal_amount", sa.BigInteger(), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_fixed_assets"),
        _fk("org_id", "businesses", "CASCADE"),
        _fk("asset_account_id", "accounts", "RESTRICT"),
        _fk("expense_account_id", "accounts", "RESTRICT"),
        _fk("accumulated_account_id", "accounts", "RESTRICT"),
        sa.CheckConstraint("method IN ('straight', 'declining')", name="ck_fixed_assets_method_known"),
        sa.CheckConstraint("status IN ('active', 'disposed')", name="ck_fixed_assets_status_known"),
    )
    op.create_index("ix_fixed_assets_org_id", "fixed_assets", ["org_id"])
    op.execute("ALTER TABLE fixed_assets ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE fixed_assets FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON fixed_assets USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON fixed_assets TO finance_app")


def downgrade() -> None:
    op.drop_table("fixed_assets")
