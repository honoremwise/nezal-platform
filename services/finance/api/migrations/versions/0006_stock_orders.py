"""Stock kept in the books (products not sold at a Nezal POS till), and quotes, sales orders and purchase orders.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def _fk(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    for seq in ("quote_seq", "sales_order_seq", "purchase_order_seq"):
        op.add_column("businesses", sa.Column(seq, sa.Integer(), nullable=False, server_default="0"))
    op.add_column("items", sa.Column("track_stock", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("items", sa.Column("sku", sa.String(40), nullable=True))
    op.add_column("items", sa.Column("on_hand", sa.Numeric(14, 3), nullable=False, server_default="0"))
    op.add_column("items", sa.Column("stock_value", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("items", sa.Column("reorder_level", sa.Numeric(14, 3), nullable=True))

    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(14), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reference", sa.String(80), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("subtotal", sa.BigInteger(), nullable=False),
        sa.Column("tax", sa.BigInteger(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_orders"),
        _fk("orders", "org_id", "businesses", "CASCADE"),
        _fk("orders", "contact_id", "contacts", "RESTRICT"),
        sa.UniqueConstraint("org_id", "kind", "number", name="uq_orders_org_kind_number"),
        sa.CheckConstraint("kind IN ('quote', 'sales_order', 'purchase_order')", name="ck_orders_kind_known"),
        sa.CheckConstraint("status IN ('draft', 'sent', 'accepted', 'declined', 'open', 'partial', 'received', 'done', 'cancelled')",
                           name="ck_orders_status_known"),
    )
    op.create_index("ix_orders_org_id", "orders", ["org_id"])
    op.create_index("ix_orders_contact_id", "orders", ["contact_id"])

    op.create_table(
        "order_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("tax", sa.BigInteger(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("tax_rate_id", sa.Uuid(), nullable=True),
        sa.Column("received", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.Column("invoiced", sa.Numeric(14, 3), nullable=False, server_default="0"),
        sa.PrimaryKeyConstraint("id", name="pk_order_lines"),
        _fk("order_lines", "org_id", "businesses", "CASCADE"),
        _fk("order_lines", "order_id", "orders", "CASCADE"),
        _fk("order_lines", "item_id", "items", "SET NULL"),
        _fk("order_lines", "account_id", "accounts", "RESTRICT"),
        _fk("order_lines", "tax_rate_id", "tax_rates", "SET NULL"),
    )
    op.create_index("ix_order_lines_org_id", "order_lines", ["org_id"])
    op.create_index("ix_order_lines_order_id", "order_lines", ["order_id"])

    for table in ("invoice_lines", "bill_lines"):
        op.add_column(table, sa.Column("order_line_id", sa.Uuid(), nullable=True))
        op.create_foreign_key(f"fk_{table}_order_line_id_order_lines", table, "order_lines", ["order_line_id"], ["id"],
                              ondelete="SET NULL")

    op.create_table(
        "stock_moves",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("journal_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_stock_moves"),
        _fk("stock_moves", "org_id", "businesses", "CASCADE"),
        _fk("stock_moves", "item_id", "items", "CASCADE"),
    )
    op.create_index("ix_stock_moves_org_id", "stock_moves", ["org_id"])
    op.create_index("ix_stock_moves_source_id", "stock_moves", ["source_id"])
    op.create_index("ix_stock_moves_item_date", "stock_moves", ["item_id", "date"])

    for table in ("orders", "order_lines", "stock_moves"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON orders, order_lines, stock_moves TO finance_app")


def downgrade() -> None:
    op.drop_table("stock_moves")
    for table in ("invoice_lines", "bill_lines"):
        op.drop_constraint(f"fk_{table}_order_line_id_order_lines", table, type_="foreignkey")
        op.drop_column(table, "order_line_id")
    op.drop_table("order_lines")
    op.drop_table("orders")
    for column in ("reorder_level", "stock_value", "on_hand", "sku", "track_stock"):
        op.drop_column("items", column)
    for seq in ("purchase_order_seq", "sales_order_seq", "quote_seq"):
        op.drop_column("businesses", seq)
