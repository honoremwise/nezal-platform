"""Stock: batches (lots), stock operations and the stock movement history.

The history can only grow: pos_app may read and add lines but never change or delete them,
so quantities on hand (the sum of the lines) can always be explained line by line.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "lots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(60), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_lots"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_lots_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_lots_product_id_products", ondelete="CASCADE"),
        sa.UniqueConstraint("org_id", "product_id", "code", name="uq_lots_org_product_code"),
    )
    op.create_index("ix_lots_org_id", "lots", ["org_id"])
    op.create_index("ix_lots_product_id", "lots", ["product_id"])

    op.create_table(
        "stock_operations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("to_branch_id", sa.Uuid(), nullable=True),
        sa.Column("reason", sa.String(30), nullable=True),
        sa.Column("note", sa.String(300), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("user_name", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_stock_operations"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_stock_operations_org_id_businesses",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_stock_operations_branch_id_branches"),
        sa.ForeignKeyConstraint(["to_branch_id"], ["branches.id"], name="fk_stock_operations_to_branch_id_branches"),
        sa.CheckConstraint("kind IN ('receive', 'adjust', 'transfer', 'count')", name="ck_stock_operations_kind_known"),
    )
    op.create_index("ix_stock_operations_org_id", "stock_operations", ["org_id"])

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("operation_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("lot_id", sa.Uuid(), nullable=True),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_stock_movements"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_stock_movements_org_id_businesses",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["operation_id"], ["stock_operations.id"],
                                name="fk_stock_movements_operation_id_stock_operations", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_stock_movements_branch_id_branches"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_stock_movements_product_id_products",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lot_id"], ["lots.id"], name="fk_stock_movements_lot_id_lots"),
        sa.CheckConstraint("quantity <> 0", name="ck_stock_movements_quantity_not_zero"),
    )
    op.create_index("ix_stock_movements_org_id", "stock_movements", ["org_id"])
    op.create_index("ix_stock_movements_operation_id", "stock_movements", ["operation_id"])
    op.create_index("ix_stock_movements_product_id", "stock_movements", ["product_id"])
    op.create_index("ix_stock_movements_balance", "stock_movements", ["branch_id", "product_id", "lot_id"])

    for table in ("lots", "stock_operations", "stock_movements"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )

    op.execute("GRANT SELECT, INSERT, UPDATE ON lots TO pos_app")
    # The history only grows: no UPDATE or DELETE for the app.
    op.execute("REVOKE ALL ON stock_operations, stock_movements FROM pos_app")
    op.execute("GRANT SELECT, INSERT ON stock_operations, stock_movements TO pos_app")


def downgrade() -> None:
    for table in ("stock_movements", "stock_operations", "lots"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
    op.drop_index("ix_stock_movements_balance", table_name="stock_movements")
    op.drop_index("ix_stock_movements_product_id", table_name="stock_movements")
    op.drop_index("ix_stock_movements_operation_id", table_name="stock_movements")
    op.drop_index("ix_stock_movements_org_id", table_name="stock_movements")
    op.drop_table("stock_movements")
    op.drop_index("ix_stock_operations_org_id", table_name="stock_operations")
    op.drop_table("stock_operations")
    op.drop_index("ix_lots_product_id", table_name="lots")
    op.drop_index("ix_lots_org_id", table_name="lots")
    op.drop_table("lots")
