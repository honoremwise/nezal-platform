"""Businesses, branches, categories and products, with row-level security.

The app works as the pos_app role (a role without login that the connecting user switches to).
Row-level security lets pos_app see and change only the rows of the business named in the
transaction setting app.org_id, so one business can never read another's data, even through a
query that forgot its filter.

Revision ID: 0001
Revises:
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
TENANT = ("branches", "categories", "products")
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pos_app') THEN
                CREATE ROLE pos_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT pos_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_businesses"),
        sa.UniqueConstraint("slug", name="uq_businesses_slug"),
    )
    op.create_table(
        "branches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("address", sa.String(200), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_branches"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_branches_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "name", name="uq_branches_org_name"),
    )
    op.create_index("ix_branches_org_id", "branches", ["org_id"])
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_categories"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_categories_org_id_businesses", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "name", name="uq_categories_org_name"),
    )
    op.create_index("ix_categories_org_id", "categories", ["org_id"])
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("sku", sa.String(40), nullable=False),
        sa.Column("barcode", sa.String(64), nullable=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("vat_class", sa.String(1), nullable=False),
        sa.Column("tracks_lots", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_products"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_products_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="fk_products_category_id_categories",
                                ondelete="SET NULL"),
        sa.UniqueConstraint("org_id", "sku", name="uq_products_org_sku"),
        sa.UniqueConstraint("org_id", "barcode", name="uq_products_org_barcode"),
        sa.CheckConstraint("price >= 0", name="ck_products_price_not_negative"),
        sa.CheckConstraint("vat_class IN ('A', 'B', 'C', 'D')", name="ck_products_vat_class_known"),
    )
    op.create_index("ix_products_org_id", "products", ["org_id"])

    # Row-level security: each table shows pos_app only the current business's rows.
    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE businesses FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )

    op.execute("GRANT USAGE ON SCHEMA public TO pos_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON businesses, branches, categories, products TO pos_app")
    # Tables added by later migrations are usable by pos_app too (each still needs its own policy).
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO pos_app")


def downgrade() -> None:
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM pos_app")
    for table in ("products", "categories", "branches", "businesses"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
    op.drop_index("ix_products_org_id", table_name="products")
    op.drop_table("products")
    op.drop_index("ix_categories_org_id", table_name="categories")
    op.drop_table("categories")
    op.drop_index("ix_branches_org_id", table_name="branches")
    op.drop_table("branches")
    op.drop_table("businesses")
    op.execute("REVOKE USAGE ON SCHEMA public FROM pos_app")
