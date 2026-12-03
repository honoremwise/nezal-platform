"""Nezal Finance: the chart of accounts, VAT rates, customers and vendors, products and services, journals and their
lines, invoices, bills, payments, bank statement lines, budgets, the audit history and the email log, with row-level
security.

The app works as the finance_app role (a role without login that the connecting user switches to). Row-level
security lets finance_app see and change only the rows of the business named in the transaction setting app.org_id.

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TZ = sa.DateTime(timezone=True)
CURRENT_ORG = "NULLIF(current_setting('app.org_id', true), '')::uuid"
TENANT = ("accounts", "tax_rates", "contacts", "items", "journals", "journal_lines", "invoices", "invoice_lines",
          "bills", "bill_lines", "payments", "bank_lines", "budgets", "audit_log", "email_log")


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), nullable=False)


def _org(table: str) -> list:
    return [sa.Column("org_id", sa.Uuid(), nullable=False),
            sa.ForeignKeyConstraint(["org_id"], ["businesses.id"], name=f"fk_{table}_org_id_businesses", ondelete="CASCADE")]


def _fk(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=f"fk_{table}_{column}_{target}", ondelete=ondelete)


def _document(table: str) -> list:
    return [
        _id(), *_org(table),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(5), nullable=False),
        sa.Column("reference", sa.String(80), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("subtotal", sa.BigInteger(), nullable=False),
        sa.Column("tax", sa.BigInteger(), nullable=False),
        sa.Column("total", sa.BigInteger(), nullable=False),
        sa.Column("paid", sa.BigInteger(), nullable=False),
        sa.Column("journal_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        _fk(table, "contact_id", "contacts", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
        sa.UniqueConstraint("org_id", "number", name=f"uq_{table}_org_number"),
        sa.CheckConstraint("status IN ('draft', 'open', 'paid', 'void')", name=f"ck_{table}_status_known"),
    ]


def _line(table: str, parent: str) -> list:
    return [
        _id(), *_org(table),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("tax", sa.BigInteger(), nullable=False),
        sa.Column(f"{parent}_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("tax_rate_id", sa.Uuid(), nullable=True),
        _fk(table, f"{parent}_id", f"{parent}s", "CASCADE"),
        _fk(table, "item_id", "items", "SET NULL"),
        _fk(table, "account_id", "accounts", "RESTRICT"),
        _fk(table, "tax_rate_id", "tax_rates", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_app') THEN
                CREATE ROLE finance_app NOLOGIN NOSUPERUSER NOBYPASSRLS;
            END IF;
        END $$;
        """
    )
    op.execute("GRANT finance_app TO CURRENT_USER")

    op.create_table(
        "businesses",
        _id(),
        sa.Column("slug", sa.String(32), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="RWF"),
        sa.Column("fiscal_start_month", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("vat_registered", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("tin", sa.String(30), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("invoice_note", sa.String(500), nullable=True),
        sa.Column("closed_until", sa.Date(), nullable=True),
        sa.Column("emails_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("invoice_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("bill_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("journal_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_businesses"),
        sa.UniqueConstraint("slug", name="uq_businesses_slug"),
    )
    op.create_table(
        "accounts",
        _id(), *_org("accounts"),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("type", sa.String(10), nullable=False),
        sa.Column("detail", sa.String(30), nullable=False),
        sa.Column("key", sa.String(30), nullable=True),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("bank_number", sa.String(60), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_accounts"),
        sa.UniqueConstraint("org_id", "code", name="uq_accounts_org_code"),
        sa.UniqueConstraint("org_id", "key", name="uq_accounts_org_key"),
        sa.CheckConstraint("type IN ('asset', 'liability', 'equity', 'income', 'expense')", name="ck_accounts_type_known"),
    )
    op.create_table(
        "tax_rates",
        _id(), *_org("tax_rates"),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("rate", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tax_rates"),
        sa.UniqueConstraint("org_id", "name", name="uq_tax_rates_org_name"),
    )
    op.create_table(
        "contacts",
        _id(), *_org("contacts"),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(254), nullable=True),
        sa.Column("phone", sa.String(30), nullable=True),
        sa.Column("tin", sa.String(30), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("terms_days", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_contacts"),
        sa.UniqueConstraint("org_id", "name", name="uq_contacts_org_name"),
        sa.CheckConstraint("kind IN ('customer', 'vendor', 'both')", name="ck_contacts_kind_known"),
    )
    op.create_table(
        "items",
        _id(), *_org("items"),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("sale_price", sa.BigInteger(), nullable=True),
        sa.Column("purchase_price", sa.BigInteger(), nullable=True),
        sa.Column("income_account_id", sa.Uuid(), nullable=True),
        sa.Column("expense_account_id", sa.Uuid(), nullable=True),
        sa.Column("tax_rate_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        _fk("items", "income_account_id", "accounts", "SET NULL"),
        _fk("items", "expense_account_id", "accounts", "SET NULL"),
        _fk("items", "tax_rate_id", "tax_rates", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_items"),
        sa.UniqueConstraint("org_id", "name", name="uq_items_org_name"),
    )
    op.create_table(
        "journals",
        _id(), *_org("journals"),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("memo", sa.String(300), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("external_key", sa.String(120), nullable=True),
        sa.Column("reversed_by", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("journals", "contact_id", "contacts", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_journals"),
        sa.UniqueConstraint("org_id", "number", name="uq_journals_org_number"),
    )
    op.create_index("ix_journals_org_date", "journals", ["org_id", "date"])
    op.create_index("ix_journals_source_id", "journals", ["source_id"])
    op.create_table(
        "journal_lines",
        _id(), *_org("journal_lines"),
        sa.Column("journal_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("debit", sa.BigInteger(), nullable=False),
        sa.Column("credit", sa.BigInteger(), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("contact_id", sa.Uuid(), nullable=True),
        sa.Column("reconciled", sa.Boolean(), nullable=False),
        _fk("journal_lines", "journal_id", "journals", "CASCADE"),
        _fk("journal_lines", "account_id", "accounts", "RESTRICT"),
        _fk("journal_lines", "contact_id", "contacts", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_journal_lines"),
        sa.CheckConstraint("debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0)", name="ck_journal_lines_one_side"),
    )
    op.create_index("ix_journal_lines_org_account", "journal_lines", ["org_id", "account_id"])
    op.create_index("ix_journal_lines_journal_id", "journal_lines", ["journal_id"])
    op.create_table("invoices", *_document("invoices"), sa.Column("sent_at", TZ, nullable=True))
    op.create_index("ix_invoices_contact_id", "invoices", ["contact_id"])
    op.create_table("bills", *_document("bills"))
    op.create_index("ix_bills_contact_id", "bills", ["contact_id"])
    op.create_table("invoice_lines", *_line("invoice_lines", "invoice"))
    op.create_index("ix_invoice_lines_invoice_id", "invoice_lines", ["invoice_id"])
    op.create_table("bill_lines", *_line("bill_lines", "bill"))
    op.create_index("ix_bill_lines_bill_id", "bill_lines", ["bill_id"])
    op.create_table(
        "payments",
        _id(), *_org("payments"),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=True),
        sa.Column("bill_id", sa.Uuid(), nullable=True),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("reference", sa.String(80), nullable=True),
        sa.Column("journal_id", sa.Uuid(), nullable=True),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        _fk("payments", "contact_id", "contacts", "RESTRICT"),
        _fk("payments", "invoice_id", "invoices", "CASCADE"),
        _fk("payments", "bill_id", "bills", "CASCADE"),
        _fk("payments", "account_id", "accounts", "RESTRICT"),
        sa.PrimaryKeyConstraint("id", name="pk_payments"),
        sa.CheckConstraint("kind IN ('received', 'made')", name="ck_payments_kind_known"),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
    )
    op.create_index("ix_payments_invoice_id", "payments", ["invoice_id"])
    op.create_index("ix_payments_bill_id", "payments", ["bill_id"])
    op.create_table(
        "bank_lines",
        _id(), *_org("bank_lines"),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("reference", sa.String(80), nullable=True),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("status", sa.String(7), nullable=False),
        sa.Column("journal_line_id", sa.Uuid(), nullable=True),
        sa.Column("imported_at", TZ, nullable=False),
        _fk("bank_lines", "account_id", "accounts", "CASCADE"),
        _fk("bank_lines", "journal_line_id", "journal_lines", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_bank_lines"),
        sa.UniqueConstraint("org_id", "account_id", "fingerprint", name="uq_bank_lines_org_account"),
        sa.CheckConstraint("status IN ('new', 'matched', 'ignored')", name="ck_bank_lines_status_known"),
    )
    op.create_index("ix_bank_lines_account_id", "bank_lines", ["account_id"])
    op.create_table(
        "budgets",
        _id(), *_org("budgets"),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("amounts", JSONB(), nullable=False),
        _fk("budgets", "account_id", "accounts", "CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_budgets"),
        sa.UniqueConstraint("org_id", "year", "account_id", name="uq_budgets_org_year"),
    )
    op.create_table(
        "audit_log",
        _id(), *_org("audit_log"),
        sa.Column("at", TZ, nullable=False),
        sa.Column("who_email", sa.String(254), nullable=False),
        sa.Column("who_name", sa.String(120), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("target", sa.String(200), nullable=False),
        sa.Column("detail", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )
    op.create_index("ix_audit_log_at", "audit_log", ["at"])
    op.create_table(
        "email_log",
        _id(), *_org("email_log"),
        sa.Column("key", sa.String(160), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("to", sa.String(254), nullable=False),
        sa.Column("subject", sa.String(200), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_email_log"),
        sa.UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),
    )
    for table in TENANT:
        op.create_index(f"ix_{table}_org_id", table, ["org_id"])

    op.execute("ALTER TABLE businesses ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY business_own ON businesses USING (id = {CURRENT_ORG}) WITH CHECK (id = {CURRENT_ORG})")
    for table in TENANT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY business_own ON {table} USING (org_id = {CURRENT_ORG}) WITH CHECK (org_id = {CURRENT_ORG})")
    op.execute("GRANT USAGE ON SCHEMA public TO finance_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON businesses TO finance_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON accounts, tax_rates, contacts, items, invoices, invoice_lines, bills, "
               "bill_lines, payments, bank_lines, budgets, journals, journal_lines TO finance_app")
    op.execute("GRANT SELECT, INSERT ON audit_log, email_log TO finance_app")


def downgrade() -> None:
    for table in ("email_log", "audit_log", "budgets", "bank_lines", "payments", "bill_lines", "invoice_lines", "bills",
                  "invoices", "journal_lines", "journals", "items", "contacts", "tax_rates", "accounts", "businesses"):
        op.drop_table(table)
