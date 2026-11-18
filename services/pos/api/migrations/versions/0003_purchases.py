"""Suppliers and purchase orders; goods received against an order are linked to it.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("tin", sa.String(20), nullable=True),
        sa.Column("address", sa.String(200), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_suppliers"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_suppliers_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "name", name="uq_suppliers_org_name"),
    )
    op.create_index("ix_suppliers_org_id", "suppliers", ["org_id"])

    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("expected_on", sa.Date(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("ordered_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_purchase_orders"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_purchase_orders_org_id_businesses",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], name="fk_purchase_orders_supplier_id_suppliers"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_purchase_orders_branch_id_branches"),
        sa.UniqueConstraint("org_id", "seq", name="uq_purchase_orders_org_seq"),
        sa.CheckConstraint("status IN ('draft', 'ordered', 'partly_received', 'received', 'cancelled')",
                           name="ck_purchase_orders_status_known"),
    )
    op.create_index("ix_purchase_orders_org_id", "purchase_orders", ["org_id"])

    op.create_table(
        "purchase_order_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_cost", sa.Integer(), nullable=False),
        sa.Column("received", sa.Numeric(14, 3), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_purchase_order_lines"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_purchase_order_lines_org_id_businesses",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["order_id"], ["purchase_orders.id"],
                                name="fk_purchase_order_lines_order_id_purchase_orders", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_purchase_order_lines_product_id_products"),
        sa.CheckConstraint("quantity > 0", name="ck_purchase_order_lines_quantity_positive"),
        sa.CheckConstraint("unit_cost >= 0", name="ck_purchase_order_lines_unit_cost_not_negative"),
        sa.CheckConstraint("received >= 0 AND received <= quantity", name="ck_purchase_order_lines_received_within_ordered"),
    )
    op.create_index("ix_purchase_order_lines_org_id", "purchase_order_lines", ["org_id"])
    op.create_index("ix_purchase_order_lines_order_id", "purchase_order_lines", ["order_id"])

    op.add_column("stock_operations", sa.Column("purchase_order_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_stock_operations_purchase_order_id_purchase_orders", "stock_operations",
                          "purchase_orders", ["purchase_order_id"], ["id"])
    op.create_index("ix_stock_operations_purchase_order_id", "stock_operations", ["purchase_order_id"])

    for table in ("suppliers", "purchase_orders", "purchase_order_lines"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON suppliers, purchase_orders, purchase_order_lines TO pos_app")


def downgrade() -> None:
    op.drop_index("ix_stock_operations_purchase_order_id", table_name="stock_operations")
    op.drop_constraint("fk_stock_operations_purchase_order_id_purchase_orders", "stock_operations", type_="foreignkey")
    op.drop_column("stock_operations", "purchase_order_id")
    for table in ("purchase_order_lines", "purchase_orders", "suppliers"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
    op.drop_index("ix_purchase_order_lines_order_id", table_name="purchase_order_lines")
    op.drop_index("ix_purchase_order_lines_org_id", table_name="purchase_order_lines")
    op.drop_table("purchase_order_lines")
    op.drop_index("ix_purchase_orders_org_id", table_name="purchase_orders")
    op.drop_table("purchase_orders")
    op.drop_index("ix_suppliers_org_id", table_name="suppliers")
    op.drop_table("suppliers")
