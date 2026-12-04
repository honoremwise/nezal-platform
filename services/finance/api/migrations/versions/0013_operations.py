"""Warehouses and bins, manufacturing, service management, orders in other currencies, group eliminations, webhooks,
and the members approvals are emailed to.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
Q = sa.Numeric(14, 3)


def _own(table: str) -> None:
    op.create_index(f"ix_{table}_org_id", table, ["org_id"])
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO finance_app")


def _org(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")


def _fk(table: str, col: str, ref: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([col], [f"{ref}.id"], name=f"fk_{table}_{col}_{ref}", ondelete=ondelete)


def upgrade() -> None:
    for seq in ("production_seq", "service_order_seq", "service_contract_seq"):
        op.add_column("businesses", sa.Column(seq, sa.Integer(), server_default="0", nullable=False))
    op.add_column("contacts", sa.Column("group_company_id", sa.Uuid(), nullable=True))

    op.create_table(
        "members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("name", sa.String(120), nullable=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("app_role", sa.String(10), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("seen_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_members"),
        _org("members"),
        sa.UniqueConstraint("org_id", "email", name="uq_members_org_email"),
    )
    _own("members")

    op.create_table(
        "locations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("uses_bins", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_locations"),
        _org("locations"),
        sa.UniqueConstraint("org_id", "code", name="uq_locations_org_code"),
    )
    _own("locations")
    op.create_table(
        "bins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("note", sa.String(120), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_bins"),
        _org("bins"),
        _fk("bins", "location_id", "locations", "CASCADE"),
        sa.UniqueConstraint("location_id", "code", name="uq_bins_location_code"),
    )
    op.create_index("ix_bins_location_id", "bins", ["location_id"])
    _own("bins")
    op.create_table(
        "item_stock",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("bin", sa.String(20), server_default="", nullable=False),
        sa.Column("quantity", Q, server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_item_stock"),
        _org("item_stock"),
        _fk("item_stock", "item_id", "items", "CASCADE"),
        _fk("item_stock", "location_id", "locations", "CASCADE"),
        sa.UniqueConstraint("item_id", "location_id", "bin", name="uq_item_stock_item_location_bin"),
    )
    op.create_index("ix_item_stock_item_id", "item_stock", ["item_id"])
    op.create_index("ix_item_stock_location_id", "item_stock", ["location_id"])
    _own("item_stock")

    for table in ("invoices", "bills", "orders", "stock_moves"):
        op.add_column(table, sa.Column("location_id", sa.Uuid(), nullable=True))
        op.create_foreign_key(f"fk_{table}_location_id_locations", table, "locations", ["location_id"], ["id"], ondelete="SET NULL")
    op.add_column("stock_moves", sa.Column("bin", sa.String(20), nullable=True))
    op.add_column("orders", sa.Column("currency", sa.String(3), nullable=True))
    op.add_column("orders", sa.Column("rate", sa.Numeric(18, 6), server_default="1", nullable=False))

    op.create_table(
        "boms",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("output_quantity", Q, nullable=False),
        sa.Column("labour_cost", sa.BigInteger(), nullable=False),
        sa.Column("overhead_cost", sa.BigInteger(), nullable=False),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_boms"),
        _org("boms"),
        _fk("boms", "item_id", "items", "CASCADE"),
        sa.UniqueConstraint("org_id", "item_id", name="uq_boms_org_item"),
    )
    _own("boms")
    op.create_table(
        "bom_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("bom_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", Q, nullable=False),
        sa.Column("scrap_percent", sa.Numeric(5, 2), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_bom_lines"),
        _org("bom_lines"),
        _fk("bom_lines", "bom_id", "boms", "CASCADE"),
        _fk("bom_lines", "item_id", "items", "RESTRICT"),
    )
    op.create_index("ix_bom_lines_bom_id", "bom_lines", ["bom_id"])
    _own("bom_lines")
    op.create_table(
        "production_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", Q, nullable=False),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("finished_on", sa.Date(), nullable=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("components", JSONB(), nullable=False),
        sa.Column("labour_cost", sa.BigInteger(), nullable=False),
        sa.Column("overhead_cost", sa.BigInteger(), nullable=False),
        sa.Column("produced", Q, nullable=False),
        sa.Column("consumed_value", sa.BigInteger(), nullable=False),
        sa.Column("output_value", sa.BigInteger(), nullable=False),
        sa.Column("journal_id", sa.Uuid(), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_production_orders"),
        _org("production_orders"),
        _fk("production_orders", "item_id", "items", "RESTRICT"),
        _fk("production_orders", "location_id", "locations", "SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_production_orders_org_number"),
        sa.CheckConstraint("status IN ('planned', 'released', 'finished', 'cancelled')", name="ck_production_orders_status_known"),
    )
    _own("production_orders")

    op.create_table(
        "service_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("serial", sa.String(80), nullable=True),
        sa.Column("warranty_until", sa.Date(), nullable=True),
        sa.Column("place", sa.String(200), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_service_items"),
        _org("service_items"),
        _fk("service_items", "contact_id", "contacts", "RESTRICT"),
        _fk("service_items", "item_id", "items", "SET NULL"),
    )
    op.create_index("ix_service_items_contact_id", "service_items", ["contact_id"])
    _own("service_items")
    op.create_table(
        "service_contracts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("starts", sa.Date(), nullable=False),
        sa.Column("ends", sa.Date(), nullable=True),
        sa.Column("period", sa.String(9), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("tax_rate_id", sa.Uuid(), nullable=True),
        sa.Column("next_invoice", sa.Date(), nullable=True),
        sa.Column("covers_labour", sa.Boolean(), nullable=False),
        sa.Column("covers_parts", sa.Boolean(), nullable=False),
        sa.Column("item_ids", JSONB(), nullable=False),
        sa.Column("status", sa.String(9), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_service_contracts"),
        _org("service_contracts"),
        _fk("service_contracts", "contact_id", "contacts", "RESTRICT"),
        _fk("service_contracts", "tax_rate_id", "tax_rates", "SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_service_contracts_org_number"),
        sa.CheckConstraint("status IN ('active', 'ended', 'cancelled')", name="ck_service_contracts_status_known"),
        sa.CheckConstraint("period IN ('monthly', 'quarterly', 'yearly')", name="ck_service_contracts_period_known"),
    )
    op.create_index("ix_service_contracts_contact_id", "service_contracts", ["contact_id"])
    _own("service_contracts")
    op.create_table(
        "service_orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("service_item_id", sa.Uuid(), nullable=True),
        sa.Column("contract_id", sa.Uuid(), nullable=True),
        sa.Column("location_id", sa.Uuid(), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("problem", sa.String(1000), nullable=False),
        sa.Column("resolution", sa.String(1000), nullable=True),
        sa.Column("priority", sa.String(6), nullable=False),
        sa.Column("status", sa.String(11), nullable=False),
        sa.Column("assigned_to", sa.String(254), nullable=True),
        sa.Column("covered", sa.String(8), nullable=True),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("journal_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("finished_at", TZ, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_service_orders"),
        _org("service_orders"),
        _fk("service_orders", "contact_id", "contacts", "RESTRICT"),
        _fk("service_orders", "service_item_id", "service_items", "SET NULL"),
        _fk("service_orders", "contract_id", "service_contracts", "SET NULL"),
        _fk("service_orders", "location_id", "locations", "SET NULL"),
        sa.UniqueConstraint("org_id", "number", name="uq_service_orders_org_number"),
        sa.CheckConstraint("status IN ('open', 'in_progress', 'finished', 'invoiced', 'cancelled')", name="ck_service_orders_status_known"),
        sa.CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="ck_service_orders_priority_known"),
    )
    op.create_index("ix_service_orders_contact_id", "service_orders", ["contact_id"])
    _own("service_orders")
    op.create_table(
        "service_order_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", Q, nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("tax", sa.BigInteger(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(6), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("tax_rate_id", sa.Uuid(), nullable=True),
        sa.Column("billable", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_service_order_lines"),
        _org("service_order_lines"),
        _fk("service_order_lines", "order_id", "service_orders", "CASCADE"),
        _fk("service_order_lines", "item_id", "items", "SET NULL"),
        _fk("service_order_lines", "tax_rate_id", "tax_rates", "SET NULL"),
    )
    op.create_index("ix_service_order_lines_order_id", "service_order_lines", ["order_id"])
    _own("service_order_lines")

    op.create_table(
        "webhooks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.String(500), nullable=False),
        sa.Column("secret", sa.String(64), nullable=False),
        sa.Column("events", JSONB(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("last_status", sa.Integer(), nullable=True),
        sa.Column("last_sent_at", TZ, nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_webhooks"),
        _org("webhooks"),
    )
    _own("webhooks")
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("webhook_id", sa.Uuid(), nullable=False),
        sa.Column("event", sa.String(60), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_try_at", TZ, nullable=False),
        sa.Column("response_code", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(300), nullable=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("sent_at", TZ, nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_webhook_deliveries"),
        _fk("webhook_deliveries", "webhook_id", "webhooks", "CASCADE"),
    )
    op.create_index("ix_webhook_deliveries_org_id", "webhook_deliveries", ["org_id"])
    op.create_index("ix_webhook_deliveries_webhook_id", "webhook_deliveries", ["webhook_id"])
    op.create_index("ix_webhook_deliveries_pending", "webhook_deliveries", ["next_try_at"], postgresql_where=sa.text("status = 'pending'"))
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON webhook_deliveries TO finance_app")


def downgrade() -> None:
    for table in ("webhook_deliveries", "webhooks", "service_order_lines", "service_orders", "service_contracts", "service_items",
                  "production_orders", "bom_lines", "boms"):
        op.drop_table(table)
    op.drop_column("orders", "rate")
    op.drop_column("orders", "currency")
    op.drop_column("stock_moves", "bin")
    for table in ("invoices", "bills", "orders", "stock_moves"):
        op.drop_constraint(f"fk_{table}_location_id_locations", table, type_="foreignkey")
        op.drop_column(table, "location_id")
    for table in ("item_stock", "bins", "locations", "members"):
        op.drop_table(table)
    op.drop_column("contacts", "group_company_id")
    for seq in ("production_seq", "service_order_seq", "service_contract_seq"):
        op.drop_column("businesses", seq)
