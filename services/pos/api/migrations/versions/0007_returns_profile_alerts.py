"""Returns (credit notes), business and receipt details, reorder levels.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-18
"""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"


def upgrade() -> None:
    for name, column in (
        ("tin", sa.Column("tin", sa.String(20), nullable=True)),
        ("vat_registered", sa.Column("vat_registered", sa.Boolean(), nullable=False, server_default=sa.true())),
        ("address", sa.Column("address", sa.String(200), nullable=True)),
        ("phone", sa.Column("phone", sa.String(32), nullable=True)),
        ("receipt_header", sa.Column("receipt_header", sa.String(300), nullable=True)),
        ("receipt_footer", sa.Column("receipt_footer", sa.String(300), nullable=True)),
    ):
        op.add_column("businesses", column)
    op.add_column("products", sa.Column("reorder_level", sa.Numeric(14, 3), nullable=True))

    op.create_table(
        "credit_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("sale_id", sa.Uuid(), nullable=False),
        sa.Column("branch_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("restock", sa.Boolean(), nullable=False),
        sa.Column("refund_method", sa.String(10), nullable=False),
        sa.Column("refund_reference", sa.String(60), nullable=True),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("vat", sa.Integer(), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_name", sa.String(120), nullable=False),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("decided_by_name", sa.String(120), nullable=True),
        sa.Column("decided_at", TZ, nullable=True),
        sa.Column("decision_note", sa.String(200), nullable=True),
        sa.Column("shift_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_credit_notes"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_credit_notes_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name="fk_credit_notes_sale_id_sales"),
        sa.ForeignKeyConstraint(["branch_id"], ["branches.id"], name="fk_credit_notes_branch_id_branches"),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], name="fk_credit_notes_shift_id_shifts"),
        sa.UniqueConstraint("org_id", "seq", name="uq_credit_notes_org_seq"),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="ck_credit_notes_status_known"),
        sa.CheckConstraint("refund_method IN ('cash', 'momo', 'card', 'credit')", name="ck_credit_notes_refund_method_known"),
    )
    op.create_index("ix_credit_notes_org_id", "credit_notes", ["org_id"])
    op.create_index("ix_credit_notes_sale_id", "credit_notes", ["sale_id"])
    op.create_index("ix_credit_notes_status", "credit_notes", ["status"])
    op.create_index("ix_credit_notes_shift_id", "credit_notes", ["shift_id"])

    op.create_table(
        "credit_note_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("credit_note_id", sa.Uuid(), nullable=False),
        sa.Column("sale_line_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("vat", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_credit_note_lines"),
        sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name="fk_credit_note_lines_org_id_businesses", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["credit_note_id"], ["credit_notes.id"], name="fk_credit_note_lines_credit_note_id_credit_notes",
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sale_line_id"], ["sale_lines.id"], name="fk_credit_note_lines_sale_line_id_sale_lines"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name="fk_credit_note_lines_product_id_products"),
        sa.CheckConstraint("quantity > 0", name="ck_credit_note_lines_quantity_positive"),
    )
    op.create_index("ix_credit_note_lines_org_id", "credit_note_lines", ["org_id"])
    op.create_index("ix_credit_note_lines_credit_note_id", "credit_note_lines", ["credit_note_id"])
    op.create_index("ix_credit_note_lines_sale_line_id", "credit_note_lines", ["sale_line_id"])

    for table in ("credit_notes", "credit_note_lines"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})"
        )
    # A credit note's decision is recorded once; its lines never change.
    op.execute("REVOKE ALL ON credit_notes, credit_note_lines FROM pos_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON credit_notes TO pos_app")
    op.execute("GRANT SELECT, INSERT ON credit_note_lines TO pos_app")
    op.execute("GRANT UPDATE ON businesses TO pos_app")

    op.add_column("stock_operations", sa.Column("credit_note_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_stock_operations_credit_note_id_credit_notes", "stock_operations", "credit_notes",
                          ["credit_note_id"], ["id"])
    op.create_index("ix_stock_operations_credit_note_id", "stock_operations", ["credit_note_id"])
    op.drop_constraint("ck_stock_operations_kind_known", "stock_operations", type_="check")
    op.create_check_constraint("ck_stock_operations_kind_known", "stock_operations",
                               "kind IN ('receive', 'adjust', 'transfer', 'count', 'sale', 'return')")


def downgrade() -> None:
    op.drop_constraint("ck_stock_operations_kind_known", "stock_operations", type_="check")
    op.create_check_constraint("ck_stock_operations_kind_known", "stock_operations",
                               "kind IN ('receive', 'adjust', 'transfer', 'count', 'sale')")
    op.drop_index("ix_stock_operations_credit_note_id", table_name="stock_operations")
    op.drop_constraint("fk_stock_operations_credit_note_id_credit_notes", "stock_operations", type_="foreignkey")
    op.drop_column("stock_operations", "credit_note_id")
    for table in ("credit_note_lines", "credit_notes"):
        op.execute(f"DROP POLICY IF EXISTS business_own ON {table}")
        op.drop_table(table)
    op.drop_column("products", "reorder_level")
    for name in ("receipt_footer", "receipt_header", "phone", "address", "vat_registered", "tin"):
        op.drop_column("businesses", name)
