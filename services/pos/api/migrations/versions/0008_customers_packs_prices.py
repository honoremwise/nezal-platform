"""Customers and sales on account, packs (box of 10...), branch prices from a date, held baskets.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
QTY = sa.Numeric(14, 3)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("customers", "customer_payments", "product_packs", "product_prices", "held_baskets")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), nullable=False), *org("customers"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("tin", sa.String(20), nullable=True),
        sa.Column("address", sa.String(200), nullable=True),
        sa.Column("credit_limit", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customers"),
        sa.UniqueConstraint("org_id", "phone", name="uq_customers_org_phone"),
        sa.CheckConstraint("credit_limit >= 0", name="ck_customers_credit_limit_not_negative"),
    )
    op.create_table(
        "customer_payments",
        sa.Column("id", sa.Uuid(), nullable=False), *org("customer_payments"),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("shift_id", sa.Uuid(), nullable=True),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("reference", sa.String(60), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_customer_payments"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], name="fk_customer_payments_customer_id_customers"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_customer_payments_branch_id_branches"),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], name="fk_customer_payments_shift_id_shifts"),
        sa.CheckConstraint("method IN ('cash', 'momo', 'card')", name="ck_customer_payments_method_known"),
        sa.CheckConstraint("amount > 0", name="ck_customer_payments_amount_positive"),
    )
    op.create_index("ix_customer_payments_customer_id", "customer_payments", ["customer_id"])
    op.create_index("ix_customer_payments_shift_id", "customer_payments", ["shift_id"])
    op.create_index("ix_customer_payments_created_at", "customer_payments", ["created_at"])

    op.create_table(
        "product_packs",
        sa.Column("id", sa.Uuid(), nullable=False), *org("product_packs"),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("size", QTY, nullable=False),
        sa.Column("barcode", sa.String(64), nullable=True),
        sa.Column("price", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_product_packs"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_product_packs_product_id_products",
                                ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "barcode", name="uq_product_packs_org_barcode"),
        sa.CheckConstraint("size > 0", name="ck_product_packs_size_positive"),
        sa.CheckConstraint("price IS NULL OR price >= 0", name="ck_product_packs_price_not_negative"),
    )
    op.create_index("ix_product_packs_product_id", "product_packs", ["product_id"])

    op.create_table(
        "product_prices",
        sa.Column("id", sa.Uuid(), nullable=False), *org("product_prices"),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=True),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_product_prices"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_product_prices_product_id_products",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_product_prices_branch_id_branches",
                                ondelete="CASCADE"),
        sa.CheckConstraint("price >= 0", name="ck_product_prices_price_not_negative"),
    )
    op.create_index("ix_product_prices_product_id", "product_prices", ["product_id"])

    op.create_table(
        "held_baskets",
        sa.Column("id", sa.Uuid(), nullable=False), *org("held_baskets"),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("label", sa.String(120), nullable=True),
        sa.Column("basket", JSONB(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("items", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_held_baskets"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_held_baskets_branch_id_branches",
                                ondelete="CASCADE"),
    )
    op.create_index("ix_held_baskets_branch_id", "held_baskets", ["branch_id"])

    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    # Payments towards a customer's debt are kept as they were made.
    op.execute("REVOKE ALL ON customer_payments FROM pos_app")
    op.execute("GRANT SELECT, INSERT ON customer_payments TO pos_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON customers, product_packs TO pos_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON product_prices, held_baskets TO pos_app")

    # Sales: the customer, and packs on lines.
    op.add_column("sales", sa.Column("customer_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_sales_customer_id_customers", "sales", "customers", ["customer_id"], ["id"])
    op.create_index("ix_sales_customer_id", "sales", ["customer_id"])
    for table in ("sale_lines", "purchase_order_lines"):
        op.add_column(table, sa.Column("pack_id", sa.Uuid(), nullable=True))
        op.add_column(table, sa.Column("pack_name", sa.String(60), nullable=True))
        op.add_column(table, sa.Column("pack_size", QTY, nullable=True))
        op.create_foreign_key(f"fk_{table}_pack_id_product_packs", table, "product_packs", ["pack_id"], ["id"])
    op.add_column("purchase_order_lines", sa.Column("pack_cost", sa.Integer(), nullable=True))

    # "On account": paid later by the customer; a return can be refunded to the account.
    op.drop_constraint("ck_sale_payments_method_known", "sale_payments", type_="check")
    op.create_check_constraint("ck_sale_payments_method_known", "sale_payments",
                               "method IN ('cash', 'momo', 'card', 'account')")
    op.drop_constraint("ck_credit_notes_refund_method_known", "credit_notes", type_="check")
    op.create_check_constraint("ck_credit_notes_refund_method_known", "credit_notes",
                               "refund_method IN ('cash', 'momo', 'card', 'account')")


def downgrade() -> None:
    op.drop_constraint("ck_credit_notes_refund_method_known", "credit_notes", type_="check")
    op.create_check_constraint("ck_credit_notes_refund_method_known", "credit_notes",
                               "refund_method IN ('cash', 'momo', 'card', 'credit')")
    op.drop_constraint("ck_sale_payments_method_known", "sale_payments", type_="check")
    op.create_check_constraint("ck_sale_payments_method_known", "sale_payments", "method IN ('cash', 'momo', 'card')")
    op.drop_column("purchase_order_lines", "pack_cost")
    for table in ("sale_lines", "purchase_order_lines"):
        op.drop_constraint(f"fk_{table}_pack_id_product_packs", table, type_="foreignkey")
        for column in ("pack_size", "pack_name", "pack_id"):
            op.drop_column(table, column)
    op.drop_index("ix_sales_customer_id", table_name="sales")
    op.drop_constraint("fk_sales_customer_id_customers", "sales", type_="foreignkey")
    op.drop_column("sales", "customer_id")
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
