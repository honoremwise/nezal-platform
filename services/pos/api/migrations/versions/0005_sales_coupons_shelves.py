"""Shifts, sales (receipts), payments, coupons and promotions, and shelf locations.

Receipts are never edited: the app may only read and add sales, their lines, payments and
discounts.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
Q = sa.Numeric(14, 3)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("shifts", "coupons", "coupon_targets", "sales", "sale_lines", "sale_payments", "sale_discounts",
       "product_shelves")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.create_table(
        "shifts",
        sa.Column("id", sa.Uuid(), nullable=False), *org("shifts"),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("opening_float", sa.Integer(), nullable=False),
        sa.Column("opened_at", TZ, nullable=False),
        sa.Column("closed_at", TZ, nullable=True),
        sa.Column("expected_cash", sa.Integer(), nullable=True),
        sa.Column("counted_cash", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_shifts"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_shifts_branch_id_branches"),
    )

    op.create_table(
        "coupons",
        sa.Column("id", sa.Uuid(), nullable=False), *org("coupons"),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("code", sa.String(30), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("percent", sa.Integer(), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=True),
        sa.Column("buy_qty", sa.Integer(), nullable=True),
        sa.Column("get_qty", sa.Integer(), nullable=True),
        sa.Column("applies_to", sa.String(12), nullable=False),
        sa.Column("min_spend", sa.Integer(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("max_uses", sa.Integer(), nullable=True),
        sa.Column("once_per_customer", sa.Boolean(), nullable=False),
        sa.Column("automatic", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_coupons"),
        sa.UniqueConstraint("org_id", "code", name="uq_coupons_org_code"),
        sa.CheckConstraint("kind IN ('percent', 'amount', 'buy_get')", name="ck_coupons_kind_known"),
        sa.CheckConstraint("applies_to IN ('all', 'categories', 'products')", name="ck_coupons_applies_to_known"),
        sa.CheckConstraint("percent IS NULL OR (percent >= 1 AND percent <= 100)", name="ck_coupons_percent_range"),
    )

    op.create_table(
        "coupon_targets",
        sa.Column("id", sa.Uuid(), nullable=False), *org("coupon_targets"),
        sa.Column("coupon_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_coupon_targets"),
        sa.ForeignKeyConstraint(["coupon_id"], ["coupons.id"], name="fk_coupon_targets_coupon_id_coupons", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="fk_coupon_targets_category_id_categories",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_coupon_targets_product_id_products",
                                ondelete="CASCADE"),
    )
    op.create_index("ix_coupon_targets_coupon_id", "coupon_targets", ["coupon_id"])

    op.create_table(
        "sales",
        sa.Column("id", sa.Uuid(), nullable=False), *org("sales"),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("shift_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=True),
        sa.Column("customer_phone", sa.String(32), nullable=True),
        sa.Column("delivery_fee", sa.Integer(), nullable=False),
        sa.Column("delivery_address", sa.String(200), nullable=True),
        sa.Column("subtotal", sa.Integer(), nullable=False),
        sa.Column("discount", sa.Integer(), nullable=False),
        sa.Column("vat", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("paid", sa.Integer(), nullable=False),
        sa.Column("change", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_sales"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_sales_branch_id_branches"),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], name="fk_sales_shift_id_shifts"),
        sa.UniqueConstraint("org_id", "seq", name="uq_sales_org_seq"),
    )
    op.create_index("ix_sales_branch_id", "sales", ["branch_id"])
    op.create_index("ix_sales_shift_id", "sales", ["shift_id"])
    op.create_index("ix_sales_customer_phone", "sales", ["customer_phone"])
    op.create_index("ix_sales_created_at", "sales", ["created_at"])

    op.create_table(
        "sale_lines",
        sa.Column("id", sa.Uuid(), nullable=False), *org("sale_lines"),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("sku", sa.String(40), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("quantity", Q, nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column("vat_class", sa.String(1), nullable=False),
        sa.Column("vat_rate", sa.Integer(), nullable=False),
        sa.Column("gross", sa.Integer(), nullable=False),
        sa.Column("discount", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("vat", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Integer(), nullable=True),
        sa.Column("prescription_number", sa.String(60), nullable=True),
        sa.Column("prescriber", sa.String(120), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sale_lines"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name="fk_sale_lines_sale_id_sales", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_sale_lines_product_id_products"),
        sa.CheckConstraint("quantity > 0", name="ck_sale_lines_quantity_positive"),
    )
    op.create_index("ix_sale_lines_sale_id", "sale_lines", ["sale_id"])
    op.create_index("ix_sale_lines_product_id", "sale_lines", ["product_id"])

    op.create_table(
        "sale_payments",
        sa.Column("id", sa.Uuid(), nullable=False), *org("sale_payments"),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("reference", sa.String(60), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_sale_payments"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name="fk_sale_payments_sale_id_sales", ondelete="CASCADE"),
        sa.CheckConstraint("method IN ('cash', 'momo', 'card')", name="ck_sale_payments_method_known"),
        sa.CheckConstraint("amount > 0", name="ck_sale_payments_amount_positive"),
    )
    op.create_index("ix_sale_payments_sale_id", "sale_payments", ["sale_id"])

    op.create_table(
        "sale_discounts",
        sa.Column("id", sa.Uuid(), nullable=False), *org("sale_discounts"),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("coupon_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("code", sa.String(30), nullable=True),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_sale_discounts"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name="fk_sale_discounts_sale_id_sales", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["coupon_id"], ["coupons.id"], name="fk_sale_discounts_coupon_id_coupons"),
    )
    op.create_index("ix_sale_discounts_sale_id", "sale_discounts", ["sale_id"])
    op.create_index("ix_sale_discounts_coupon_id", "sale_discounts", ["coupon_id"])

    op.create_table(
        "product_shelves",
        sa.Column("id", sa.Uuid(), nullable=False), *org("product_shelves"),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("shelf", sa.String(60), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_product_shelves"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_product_shelves_branch_id_branches",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_product_shelves_product_id_products",
                                ondelete="CASCADE"),
        sa.UniqueConstraint("branch_id", "product_id", name="uq_product_shelves_branch_product"),
    )
    op.create_index("ix_product_shelves_product_id", "product_shelves", ["product_id"])

    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )

    # Stock that leaves with a sale is linked to it.
    op.add_column("stock_operations", sa.Column("sale_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_stock_operations_sale_id_sales", "stock_operations", "sales", ["sale_id"], ["id"])
    op.create_index("ix_stock_operations_sale_id", "stock_operations", ["sale_id"])
    op.drop_constraint("ck_stock_operations_kind_known", "stock_operations", type_="check")
    op.create_check_constraint("ck_stock_operations_kind_known", "stock_operations",
                               "kind IN ('receive', 'adjust', 'transfer', 'count', 'sale')")

    # Receipts are never changed.
    op.execute("REVOKE ALL ON sales, sale_lines, sale_payments, sale_discounts FROM pos_app")
    op.execute("GRANT SELECT, INSERT ON sales, sale_lines, sale_payments, sale_discounts TO pos_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON shifts TO pos_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON coupons, coupon_targets, product_shelves TO pos_app")


def downgrade() -> None:
    op.drop_constraint("ck_stock_operations_kind_known", "stock_operations", type_="check")
    op.create_check_constraint("ck_stock_operations_kind_known", "stock_operations",
                               "kind IN ('receive', 'adjust', 'transfer', 'count')")
    op.drop_index("ix_stock_operations_sale_id", table_name="stock_operations")
    op.drop_constraint("fk_stock_operations_sale_id_sales", "stock_operations", type_="foreignkey")
    op.drop_column("stock_operations", "sale_id")
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
