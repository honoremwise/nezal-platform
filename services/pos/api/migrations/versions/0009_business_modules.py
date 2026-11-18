"""Business-type modules: pharmacy insurance and claims, restaurant tables, bills, kitchen tickets
and recipes, supermarket scale barcodes.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
QTY = sa.Numeric(14, 3)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
NEW = ("insurers", "insurer_products", "insurance_claims", "claim_sales",
       "dining_tables", "bills", "kitchen_tickets", "bill_items", "recipe_lines")


def org(table: str) -> list:
    return [
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE"),
    ]


def fk(table: str, column: str, target: str, ondelete: str | None = None):
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def upgrade() -> None:
    for column in (
        sa.Column("insurance_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("restaurant_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("scale_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("scale_prefix", sa.String(2), nullable=False, server_default="2"),
        sa.Column("scale_mode", sa.String(6), nullable=False, server_default="weight"),
    ):
        op.add_column("businesses", column)
    op.add_column("products", sa.Column("plu", sa.String(5), nullable=True))
    op.add_column("products", sa.Column("kitchen", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_unique_constraint("uq_products_org_plu", "products", ["org_id", "plu"])

    op.create_table(
        "insurers",
        sa.Column("id", sa.Uuid(), nullable=False), *org("insurers"),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("coverage", sa.Integer(), nullable=False),
        sa.Column("listed_only", sa.Boolean(), nullable=False),
        sa.Column("tin", sa.String(20), nullable=True),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_insurers"),
        sa.UniqueConstraint("org_id", "name", name="uq_insurers_org_name"),
        sa.CheckConstraint("coverage >= 0 AND coverage <= 100", name="ck_insurers_coverage_range"),
    )
    op.create_table(
        "insurer_products",
        sa.Column("id", sa.Uuid(), nullable=False), *org("insurer_products"),
        sa.Column("insurer_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("coverage", sa.Integer(), nullable=True),
        sa.Column("tariff", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_insurer_products"),
        fk("insurer_products", "insurer_id", "insurers", "CASCADE"),
        fk("insurer_products", "product_id", "products", "CASCADE"),
        sa.UniqueConstraint("insurer_id", "product_id", name="uq_insurer_products_insurer_product"),
        sa.CheckConstraint("coverage IS NULL OR (coverage >= 0 AND coverage <= 100)", name="ck_insurer_products_coverage_range"),
        sa.CheckConstraint("tariff IS NULL OR tariff >= 0", name="ck_insurer_products_tariff_not_negative"),
    )
    op.create_index("ix_insurer_products_product_id", "insurer_products", ["product_id"])
    op.create_table(
        "insurance_claims",
        sa.Column("id", sa.Uuid(), nullable=False), *org("insurance_claims"),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("insurer_id", sa.Uuid(), nullable=False),
        sa.Column("period_from", sa.Date(), nullable=False),
        sa.Column("period_to", sa.Date(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("paid_amount", sa.Integer(), nullable=True),
        sa.Column("paid_reference", sa.String(60), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("sent_at", TZ, nullable=True),
        sa.Column("paid_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_insurance_claims"),
        fk("insurance_claims", "insurer_id", "insurers"),
        sa.UniqueConstraint("org_id", "seq", name="uq_insurance_claims_org_seq"),
        sa.CheckConstraint("status IN ('draft', 'sent', 'paid')", name="ck_insurance_claims_status_known"),
    )
    op.create_index("ix_insurance_claims_insurer_id", "insurance_claims", ["insurer_id"])

    op.add_column("sales", sa.Column("insurer_id", sa.Uuid(), nullable=True))
    op.add_column("sales", sa.Column("member_number", sa.String(40), nullable=True))
    op.add_column("sales", sa.Column("member_name", sa.String(120), nullable=True))
    op.add_column("sales", sa.Column("insurer_share", sa.Integer(), nullable=False, server_default="0"))
    op.create_foreign_key("fk_sales_insurer_id_insurers", "sales", "insurers", ["insurer_id"], ["id"])
    op.create_index("ix_sales_insurer_id", "sales", ["insurer_id"])
    op.add_column("sale_lines", sa.Column("coverage", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("sale_lines", sa.Column("insurer_share", sa.Integer(), nullable=False, server_default="0"))
    op.drop_constraint("ck_sale_payments_method_known", "sale_payments", type_="check")
    op.create_check_constraint("ck_sale_payments_method_known", "sale_payments",
                               "method IN ('cash', 'momo', 'card', 'account', 'insurance')")

    op.create_table(
        "claim_sales",
        sa.Column("id", sa.Uuid(), nullable=False), *org("claim_sales"),
        sa.Column("claim_id", sa.Uuid(), nullable=False),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_claim_sales"),
        fk("claim_sales", "claim_id", "insurance_claims", "CASCADE"),
        fk("claim_sales", "sale_id", "sales"),
        sa.UniqueConstraint("sale_id", name="uq_claim_sales_sale_id"),
    )
    op.create_index("ix_claim_sales_claim_id", "claim_sales", ["claim_id"])

    # Restaurants.
    op.create_table(
        "dining_tables",
        sa.Column("id", sa.Uuid(), nullable=False), *org("dining_tables"),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_dining_tables"),
        fk("dining_tables", "branch_id", "branches", "CASCADE"),
        sa.UniqueConstraint("branch_id", "name", name="uq_dining_tables_branch_name"),
    )
    op.create_table(
        "bills",
        sa.Column("id", sa.Uuid(), nullable=False), *org("bills"),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("table_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(80), nullable=True),
        sa.Column("guests", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("opened_by_id", sa.Uuid(), nullable=False),
        sa.Column("opened_by_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("closed_at", TZ, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_bills"),
        fk("bills", "branch_id", "branches"),
        fk("bills", "table_id", "dining_tables"),
        sa.CheckConstraint("status IN ('open', 'closed', 'cancelled')", name="ck_bills_status_known"),
    )
    op.create_index("ix_bills_branch_id", "bills", ["branch_id"])
    op.create_index("ix_bills_status", "bills", ["status"])
    op.create_table(
        "kitchen_tickets",
        sa.Column("id", sa.Uuid(), nullable=False), *org("kitchen_tickets"),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("bill_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("ready_at", TZ, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_kitchen_tickets"),
        fk("kitchen_tickets", "bill_id", "bills", "CASCADE"),
        fk("kitchen_tickets", "branch_id", "branches"),
        sa.UniqueConstraint("org_id", "seq", name="uq_kitchen_tickets_org_seq"),
        sa.CheckConstraint("status IN ('new', 'ready', 'done')", name="ck_kitchen_tickets_status_known"),
    )
    op.create_index("ix_kitchen_tickets_bill_id", "kitchen_tickets", ["bill_id"])
    op.create_index("ix_kitchen_tickets_branch_id", "kitchen_tickets", ["branch_id"])
    op.create_index("ix_kitchen_tickets_status", "kitchen_tickets", ["status"])
    op.create_table(
        "bill_items",
        sa.Column("id", sa.Uuid(), nullable=False), *org("bill_items"),
        sa.Column("bill_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("pack_id", sa.Uuid(), nullable=True),
        sa.Column("quantity", QTY, nullable=False),
        sa.Column("paid_quantity", QTY, nullable=False),
        sa.Column("note", sa.String(120), nullable=True),
        sa.Column("status", sa.String(6), nullable=False),
        sa.Column("ticket_id", sa.Uuid(), nullable=True),
        sa.Column("void_reason", sa.String(120), nullable=True),
        sa.Column("added_by_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_bill_items"),
        fk("bill_items", "bill_id", "bills", "CASCADE"),
        fk("bill_items", "product_id", "products"),
        fk("bill_items", "pack_id", "product_packs"),
        fk("bill_items", "ticket_id", "kitchen_tickets"),
        sa.CheckConstraint("quantity > 0", name="ck_bill_items_quantity_positive"),
        sa.CheckConstraint("paid_quantity >= 0 AND paid_quantity <= quantity", name="ck_bill_items_paid_within_quantity"),
        sa.CheckConstraint("status IN ('new', 'sent', 'void')", name="ck_bill_items_status_known"),
    )
    op.create_index("ix_bill_items_bill_id", "bill_items", ["bill_id"])
    op.create_table(
        "recipe_lines",
        sa.Column("id", sa.Uuid(), nullable=False), *org("recipe_lines"),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("ingredient_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", QTY, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_recipe_lines"),
        fk("recipe_lines", "product_id", "products", "CASCADE"),
        sa.ForeignKeyConstraint(["ingredient_id"], ["products.id"], name="fk_recipe_lines_ingredient_id_products"),
        sa.UniqueConstraint("product_id", "ingredient_id", name="uq_recipe_lines_product_ingredient"),
        sa.CheckConstraint("quantity > 0", name="ck_recipe_lines_quantity_positive"),
    )
    op.create_index("ix_recipe_lines_product_id", "recipe_lines", ["product_id"])
    op.add_column("sales", sa.Column("bill_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_sales_bill_id_bills", "sales", "bills", ["bill_id"], ["id"])
    op.create_index("ix_sales_bill_id", "sales", ["bill_id"])

    for table in NEW:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    # What was claimed is kept as it was sent.
    op.execute("REVOKE ALL ON claim_sales FROM pos_app")
    op.execute("GRANT SELECT, INSERT ON claim_sales TO pos_app")


def downgrade() -> None:
    op.drop_index("ix_sales_bill_id", table_name="sales")
    op.drop_constraint("fk_sales_bill_id_bills", "sales", type_="foreignkey")
    op.drop_column("sales", "bill_id")
    for table in reversed(NEW):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        if table not in ("insurers", "insurer_products", "insurance_claims"):  # dropped after the sales columns
            op.drop_table(table)
    op.drop_constraint("ck_sale_payments_method_known", "sale_payments", type_="check")
    op.create_check_constraint("ck_sale_payments_method_known", "sale_payments",
                               "method IN ('cash', 'momo', 'card', 'account')")
    for column in ("insurer_share", "coverage"):
        op.drop_column("sale_lines", column)
    op.drop_index("ix_sales_insurer_id", table_name="sales")
    op.drop_constraint("fk_sales_insurer_id_insurers", "sales", type_="foreignkey")
    for column in ("insurer_share", "member_name", "member_number", "insurer_id"):
        op.drop_column("sales", column)
    op.drop_table("insurance_claims")
    op.drop_table("insurer_products")
    op.drop_table("insurers")
    op.drop_constraint("uq_products_org_plu", "products", type_="unique")
    op.drop_column("products", "kitchen")
    op.drop_column("products", "plu")
    for column in ("scale_mode", "scale_prefix", "scale_enabled", "restaurant_enabled", "insurance_enabled"):
        op.drop_column("businesses", column)
