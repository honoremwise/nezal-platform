"""Several currencies: exchange rates; invoices, bills and payments in another currency than the business's (with
their rate, and what they are in the books); a contact's usual currency.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "exchange_rates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("rate", sa.Numeric(18, 6), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_exchange_rates"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_exchange_rates_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "currency", "day", name="uq_exchange_rates_org_currency_day"),
    )
    op.create_index("ix_exchange_rates_org_id", "exchange_rates", ["org_id"])
    op.execute("ALTER TABLE exchange_rates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE exchange_rates FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON exchange_rates USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON exchange_rates TO finance_app")
    for table in ("invoices", "bills"):
        op.add_column(table, sa.Column("currency", sa.String(3), nullable=True))
        op.add_column(table, sa.Column("rate", sa.Numeric(18, 6), nullable=False, server_default="1"))
        op.add_column(table, sa.Column("base_total", sa.BigInteger(), nullable=True))
        op.add_column(table, sa.Column("base_paid", sa.BigInteger(), nullable=False, server_default="0"))
        op.execute(f"UPDATE {table} SET base_paid = paid")
    op.add_column("payments", sa.Column("rate", sa.Numeric(18, 6), nullable=False, server_default="1"))
    op.add_column("payments", sa.Column("base_amount", sa.BigInteger(), nullable=True))
    op.add_column("payments", sa.Column("cleared", sa.BigInteger(), nullable=True))
    op.add_column("contacts", sa.Column("currency", sa.String(3), nullable=True))


def downgrade() -> None:
    op.drop_column("contacts", "currency")
    for column in ("cleared", "base_amount", "rate"):
        op.drop_column("payments", column)
    for table in ("invoices", "bills"):
        for column in ("base_paid", "base_total", "rate", "currency"):
            op.drop_column(table, column)
    op.drop_table("exchange_rates")
