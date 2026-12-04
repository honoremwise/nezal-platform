"""Nezal Finance data: double-entry bookkeeping for every business (its rows carry its Nezal organization id).

Row-level security in PostgreSQL makes each request see only its own business's rows, in addition to the org_id
filter every query adds.

Everything that moves money ends in a journal: a dated entry with lines that debit and credit accounts of the chart
of accounts, always balanced. Invoices (sales), bills (purchases), payments, expenses and manual journals each make
one when they are posted; voiding one reverses it. Reports (profit and loss, balance sheet, cash flow, aged
receivables and payables, VAT) are worked out from the journal lines. Amounts are whole units of the business's
currency (Rwandan francs have no cents).
"""

import uuid
from decimal import Decimal
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

TENANT_TABLES = ("accounts", "tax_rates", "contacts", "items", "journals", "journal_lines", "invoices", "invoice_lines",
                 "bills", "bill_lines", "payments", "bank_lines", "budgets", "audit_log", "email_log")

ACCOUNT_TYPES = ("asset", "liability", "equity", "income", "expense")
# What an account is for, within its type: reports group by it, and some accounts are found by it (bank, receivable...).
DETAILS = {
    "asset": ("bank", "cash", "receivable", "vat_in", "current_asset", "fixed_asset"),
    "liability": ("payable", "vat_out", "payroll", "current_liability", "long_term_liability"),
    "equity": ("equity", "retained"),
    "income": ("income", "other_income"),
    "expense": ("cost_of_sales", "expense", "other_expense"),
}
CONTACT_KINDS = ("customer", "vendor", "both")
DOC_STATUSES = ("draft", "open", "paid", "void")
SOURCES = ("manual", "opening", "invoice", "bill", "payment", "expense", "payroll", "pos", "desk", "campus", "stock", "asset", "production", "service", "void")


class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Business(Base):
    """This product's copy of a Nezal business, with its bookkeeping settings and what its invoices show."""

    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    currency: Mapped[str] = mapped_column(String(3), default="RWF", server_default="RWF")
    fiscal_start_month: Mapped[int] = mapped_column(Integer, default=1, server_default="1")  # the first month of its year
    vat_registered: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    tin: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(300))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    invoice_note: Mapped[str | None] = mapped_column(String(500))  # printed at the bottom of invoices (bank details...)
    # Books closed up to this date: nothing dated on or before it can be added or changed.
    closed_until: Mapped[date | None] = mapped_column(Date)
    emails_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    invoice_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    bill_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    quote_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sales_order_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    purchase_order_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    production_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    service_order_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    service_contract_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    journal_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Account(Base):
    """An account of the chart of accounts. key: the accounts the books use by themselves (receivables, payables,
    VAT, retained earnings...); bank and cash accounts carry their bank account number."""

    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("org_id", "code", name="uq_accounts_org_code"),
        UniqueConstraint("org_id", "key", name="uq_accounts_org_key"),
        CheckConstraint("type IN ('asset', 'liability', 'equity', 'income', 'expense')", name="type_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(10))
    detail: Mapped[str] = mapped_column(String(30))
    key: Mapped[str | None] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column(String(300))
    bank_number: Mapped[str | None] = mapped_column(String(60))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TaxRate(Base):
    """A VAT rate: rate in hundredths of a percent (1800 is 18%)."""

    __tablename__ = "tax_rates"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_tax_rates_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    rate: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Contact(Base):
    """A customer (sent invoices) or vendor (sends bills), or both."""

    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_contacts_org_name"),
        CheckConstraint("kind IN ('customer', 'vendor', 'both')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(30))
    tin: Mapped[str | None] = mapped_column(String(30))
    address: Mapped[str | None] = mapped_column(String(300))
    terms_days: Mapped[int] = mapped_column(Integer, default=30)  # days to pay
    notes: Mapped[str | None] = mapped_column(String(500))
    currency: Mapped[str | None] = mapped_column(String(3))  # invoices and bills in this currency by default
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    linked: Mapped[str | None] = mapped_column(String(60), index=True)  # shared from another application (desk:, pos:)
    # Another company of the same group (its Nezal business id): what is sold to it or bought from it is removed from
    # the group's reports. Also found by TIN.
    group_company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Item(Base):
    """A product or service sold or bought, with its prices, accounts and VAT rate (filled on invoice and bill lines)."""

    __tablename__ = "items"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_items_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(8), default="service")
    description: Mapped[str | None] = mapped_column(String(300))
    sale_price: Mapped[int | None] = mapped_column(BigInteger)
    purchase_price: Mapped[int | None] = mapped_column(BigInteger)
    income_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    expense_account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rates.id", ondelete="SET NULL"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    linked: Mapped[str | None] = mapped_column(String(60), index=True)  # shared from another application (desk:, pos:)
    # Stock kept here (products not sold at a Nezal POS till, which keeps its own): how many, and what they cost in all
    # (their average cost is stock_value / on_hand).
    track_stock: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    sku: Mapped[str | None] = mapped_column(String(40))
    on_hand: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    stock_value: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))


class Journal(Base):
    """A journal entry: lines that debit and credit accounts, always balanced. source says what made it (an invoice,
    a payment, payroll...) and source_id which one; a voided document's journal is reversed by a "void" journal."""

    __tablename__ = "journals"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_journals_org_number"),
                      Index("ix_journals_org_date", "org_id", "date"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    date: Mapped[date] = mapped_column(Date)
    memo: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(10), default="manual")
    source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    # Payments and expenses: who was paid or paid us (for the reports); external: the event that made it (once).
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    external_key: Mapped[str | None] = mapped_column(String(120))
    fund: Mapped[str | None] = mapped_column(String(60))  # a Service Desk payment: its source of funds ("desk:<id>")
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    lines: Mapped[list["JournalLine"]] = relationship(order_by="JournalLine.position", cascade="all, delete-orphan")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0)", name="one_side"),
        Index("ix_journal_lines_org_account", "org_id", "account_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    journal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("journals.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    debit: Mapped[int] = mapped_column(BigInteger, default=0)
    credit: Mapped[int] = mapped_column(BigInteger, default=0)
    description: Mapped[str | None] = mapped_column(String(300))
    contact_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    # Bank and cash lines: matched with a line of the bank statement (reconciled).
    reconciled: Mapped[bool] = mapped_column(Boolean, default=False)

    account: Mapped[Account] = relationship()


class _Document:
    """What invoices and bills share."""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[int] = mapped_column(Integer)
    date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(5), default="draft")
    reference: Mapped[str | None] = mapped_column(String(80))  # the customer's order number, the vendor's invoice number
    notes: Mapped[str | None] = mapped_column(String(1000))
    subtotal: Mapped[int] = mapped_column(BigInteger, default=0)
    tax: Mapped[int] = mapped_column(BigInteger, default=0)
    total: Mapped[int] = mapped_column(BigInteger, default=0)
    paid: Mapped[int] = mapped_column(BigInteger, default=0)
    journal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # In another currency than the business's: amounts above are in that currency; the books are in the business's,
    # at this rate (business currency for 1 unit). base_total: the total in the books; base_paid: cleared by payments.
    currency: Mapped[str | None] = mapped_column(String(3))
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1, server_default="1")
    base_total: Mapped[int | None] = mapped_column(BigInteger)
    base_paid: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Invoice(_Document, Base):
    """A sales invoice: a draft until it is approved (posted to the books), then open until paid; or voided."""

    __tablename__ = "invoices"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_invoices_org_number"),
                      CheckConstraint("status IN ('draft', 'open', 'paid', 'void')", name="status_known"))

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))  # goods leave from

    contact: Mapped[Contact] = relationship()
    lines: Mapped[list["InvoiceLine"]] = relationship(order_by="InvoiceLine.position", cascade="all, delete-orphan")


class Bill(_Document, Base):
    """A bill from a vendor (a purchase): a draft until approved (posted), then open until paid; or voided."""

    __tablename__ = "bills"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_bills_org_number"),
                      CheckConstraint("status IN ('draft', 'open', 'paid', 'void')", name="status_known"))

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))  # goods arrive at

    contact: Mapped[Contact] = relationship()
    lines: Mapped[list["BillLine"]] = relationship(order_by="BillLine.position", cascade="all, delete-orphan")


class _Line:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    position: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(String(300))
    quantity: Mapped[float] = mapped_column(Numeric(14, 3), default=1)
    unit_price: Mapped[int] = mapped_column(BigInteger, default=0)
    amount: Mapped[int] = mapped_column(BigInteger, default=0)  # quantity x unit price, without VAT
    tax: Mapped[int] = mapped_column(BigInteger, default=0)


class InvoiceLine(_Line, Base):
    __tablename__ = "invoice_lines"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rates.id", ondelete="SET NULL"))
    order_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("order_lines.id", ondelete="SET NULL"))  # made from an order


class BillLine(_Line, Base):
    __tablename__ = "bill_lines"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    bill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rates.id", ondelete="SET NULL"))
    order_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("order_lines.id", ondelete="SET NULL"))  # made from an order


class Payment(Base):
    """Money received for an invoice, or paid for a bill, into or out of a bank or cash account."""

    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("kind IN ('received', 'made')", name="kind_known"),
                      CheckConstraint("amount > 0", name="amount_positive"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))
    date: Mapped[date] = mapped_column(Date)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    bill_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    amount: Mapped[int] = mapped_column(BigInteger)
    method: Mapped[str] = mapped_column(String(10), default="bank")
    reference: Mapped[str | None] = mapped_column(String(80))
    journal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # A document in another currency: amount is in its currency, paid at this rate; base_amount went in or out of the
    # bank, cleared is what it took off the receivable (or payable); the difference was an exchange gain or loss.
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1, server_default="1")
    base_amount: Mapped[int | None] = mapped_column(BigInteger)
    cleared: Mapped[int | None] = mapped_column(BigInteger)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class BankLine(Base):
    """A line of a bank statement (imported from the bank's file): matched with the books' line for the same money
    (reconciled), or added to the books from here (an expense, money received), or left aside."""

    __tablename__ = "bank_lines"
    __table_args__ = (CheckConstraint("status IN ('new', 'matched', 'ignored')", name="status_known"),
                      UniqueConstraint("org_id", "account_id", "fingerprint", name="uq_bank_lines_org_account"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(300))
    reference: Mapped[str | None] = mapped_column(String(80))
    amount: Mapped[int] = mapped_column(BigInteger)  # in (+) or out (-)
    fingerprint: Mapped[str] = mapped_column(String(64))  # the same line imported twice is kept once
    status: Mapped[str] = mapped_column(String(7), default="new")
    journal_line_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("journal_lines.id", ondelete="SET NULL"))
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Budget(Base):
    """A year's budget for an account, month by month (amounts[0] is the first month of the business's year)."""

    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("org_id", "year", "account_id", name="uq_budgets_org_year"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    amounts: Mapped[list] = mapped_column(JSONB, default=list)


ORDER_KINDS = ("quote", "sales_order", "purchase_order")
ORDER_STATUSES = ("draft", "sent", "accepted", "declined", "open", "partial", "received", "done", "cancelled")


class Order(Base):
    """A quote (estimate) to a customer, a sales order, or a purchase order to a vendor: nothing in the books until goods
    are received (purchase orders) or it becomes an invoice or a bill.
    Quote: draft, sent, accepted or declined, done once made into an order or invoice. Sales order: open, partial
    (partly invoiced), done. Purchase order: draft, open (approved, sent), partial or received (goods), done (billed).
    Any of them may be cancelled."""

    __tablename__ = "orders"
    __table_args__ = (UniqueConstraint("org_id", "kind", "number", name="uq_orders_org_kind_number"),
                      CheckConstraint("kind IN ('quote', 'sales_order', 'purchase_order')", name="kind_known"),
                      CheckConstraint("status IN ('draft', 'sent', 'accepted', 'declined', 'open', 'partial', 'received', 'done', "
                                      "'cancelled')", name="status_known"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(14))
    number: Mapped[int] = mapped_column(Integer)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    # Before "date": below it, "date" names the column, not the type.
    due_date: Mapped[date | None] = mapped_column(Date)  # quote: valid until; orders: expected
    date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    reference: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(String(1000))
    subtotal: Mapped[int] = mapped_column(BigInteger, default=0)
    tax: Mapped[int] = mapped_column(BigInteger, default=0)
    total: Mapped[int] = mapped_column(BigInteger, default=0)
    source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # the quote a sales order came from
    # In another currency: prices in it; the books (goods received) at this rate (business currency for 1 unit).
    currency: Mapped[str | None] = mapped_column(String(3))
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=1, server_default="1")
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))  # goods to or from
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    contact: Mapped[Contact] = relationship()
    lines: Mapped[list["OrderLine"]] = relationship(order_by="OrderLine.position", cascade="all, delete-orphan")


class OrderLine(_Line, Base):
    """A line of an order; received: goods received so far (purchase orders); invoiced: invoiced or billed so far."""

    __tablename__ = "order_lines"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rates.id", ondelete="SET NULL"))
    received: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")
    invoiced: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")


class StockMove(Base):
    """Stock in or out of a product: quantity and value (cost) signed, in when positive. kind: opening, receipt (goods
    received for a purchase order), bill (bought without an order, or a price difference on the bill), sale (an invoice),
    adjust (a count), undo (a voided document), transfer (between locations or bins), consume and produce (production),
service (parts used on a service order)."""

    __tablename__ = "stock_moves"
    __table_args__ = (Index("ix_stock_moves_item_date", "item_id", "date"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    value: Mapped[int] = mapped_column(BigInteger)
    source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)  # the order, invoice or bill
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    bin: Mapped[str | None] = mapped_column(String(20))
    journal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


APPROVAL_KINDS = ("bill", "purchase_order", "bill_payment", "expense")


class ApprovalRule(Base):
    """Who approves a kind of document from an amount up: steps in order, each a role ("owner", "admin": owners and
    administrators, "manager": anyone who keeps the books) or a named person ({"email": ...}). The rule with the highest
    amount that applies is used."""

    __tablename__ = "approval_rules"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    min_amount: Mapped[int] = mapped_column(BigInteger, default=0)
    steps: Mapped[list] = mapped_column(JSONB, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Approval(Base):
    """A document (a bill, a purchase order) or an action (a payment, an expense: payload) waiting for its approvers.
    step: the next step to approve; the one who asked does not approve it themselves. status: waiting, approved (all
    steps done), sent_back (with a reason: asked again from the start)."""

    __tablename__ = "approvals"
    __table_args__ = (Index("ix_approvals_org_status", "org_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    doc_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    label: Mapped[str] = mapped_column(String(200))
    amount: Mapped[int] = mapped_column(BigInteger, default=0)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    steps: Mapped[list] = mapped_column(JSONB, default=list)
    step: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    requested_by: Mapped[str] = mapped_column(String(254))
    requested_name: Mapped[str] = mapped_column(String(120))
    history: Mapped[list] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class FixedAsset(Base):
    """Something the business owns and uses for years (a vehicle, a machine, computers): its cost spread over its life
    by monthly depreciation (straight line: the same each month; declining: a rate of what is left each year).
    depreciated: all the depreciation booked so far; booked_until: the last month booked."""

    __tablename__ = "fixed_assets"
    __table_args__ = (CheckConstraint("method IN ('straight', 'declining')", name="method_known"),
                      CheckConstraint("status IN ('active', 'disposed')", name="status_known"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    tag: Mapped[str | None] = mapped_column(String(40))  # the label stuck on it, a plate or serial number
    asset_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    expense_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    accumulated_account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="RESTRICT"))
    booked_until: Mapped[date | None] = mapped_column(Date)
    disposed_on: Mapped[date | None] = mapped_column(Date)
    bought_on: Mapped[date] = mapped_column(Date)
    starts_on: Mapped[date] = mapped_column(Date)  # depreciation from this month
    cost: Mapped[int] = mapped_column(BigInteger)
    residual: Mapped[int] = mapped_column(BigInteger, default=0)  # what it is still worth at the end of its life
    life_months: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(10), default="straight")
    rate: Mapped[int] = mapped_column(Integer, default=0)  # declining: per year, in hundredths of a percent
    depreciated: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(10), default="active")
    disposal_amount: Mapped[int | None] = mapped_column(BigInteger)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ExchangeRate(Base):
    """What one unit of a currency is worth in the business's currency, from a day (the latest on or before a date is
    used)."""

    __tablename__ = "exchange_rates"
    __table_args__ = (UniqueConstraint("org_id", "currency", "day", name="uq_exchange_rates_org_currency_day"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    currency: Mapped[str] = mapped_column(String(3))
    day: Mapped[date] = mapped_column(Date)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    created_by: Mapped[str] = mapped_column(String(120))


class GroupMember(Base):
    """A company whose figures this one's reports consolidate (its company group, set in the Nezal account)."""

    __tablename__ = "group_members"
    __table_args__ = (UniqueConstraint("org_id", "member_id", name="uq_group_members_org_member"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    slug: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(160))


class ApiKey(Base):
    """A key another program uses to read (or change) this business's books through the API. Only a hash of its
    secret is kept: the key is shown once, when it is made."""

    __tablename__ = "api_keys"
    __table_args__ = (UniqueConstraint("prefix", name="uq_api_keys_prefix"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(12))
    secret_hash: Mapped[str] = mapped_column(String(64))
    scope: Mapped[str] = mapped_column(String(5), default="read")  # read, or write (changes too)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class BankFeed(Base):
    """A way for statement lines to arrive by themselves on a bank or mobile money account: pushed by the bank, an
    aggregator or MTN MoMo's callbacks (JSON), or statement emails passed on by the mail provider. Its secret address is
    shown once; only a hash is kept."""

    __tablename__ = "bank_feeds"
    __table_args__ = (UniqueConstraint("prefix", name="uq_bank_feeds_prefix"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(8), default="push")  # push (JSON lines, MoMo callbacks) or email
    prefix: Mapped[str] = mapped_column(String(12))
    secret_hash: Mapped[str] = mapped_column(String(64))
    received: Mapped[int] = mapped_column(Integer, default=0)
    last_received_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class FundBudget(Base):
    """A source of funds of Nezal Service Desk (a bank account, petty cash) with its spending budget for a year: shared
    from Service Desk (what was paid from it and what approved requests still commit), changed from either side.
    account_id: its money account in the books."""

    __tablename__ = "fund_budgets"
    __table_args__ = (UniqueConstraint("org_id", "linked", name="uq_fund_budgets_org_linked"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    linked: Mapped[str] = mapped_column(String(60))  # "desk:<funding account id>"
    name: Mapped[str] = mapped_column(String(120))
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    currency: Mapped[str] = mapped_column(String(3), default="RWF")
    year: Mapped[int | None] = mapped_column(Integer)
    budget: Mapped[int | None] = mapped_column(BigInteger)
    spent: Mapped[int] = mapped_column(BigInteger, default=0)
    committed: Mapped[int] = mapped_column(BigInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Member(Base):
    """Someone of the business who uses Nezal Finance (kept when they sign in, and when their access changes in their
    Nezal account): approvals named by role are emailed to them."""

    __tablename__ = "members"
    __table_args__ = (UniqueConstraint("org_id", "email", name="uq_members_org_email"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str | None] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), default="member")
    app_role: Mapped[str] = mapped_column(String(10), default="staff")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- warehouses ----------

class Location(Base):
    """A place stock is kept: a warehouse, a shop's back room, a van. One is the default (where goods go when no
    location is named). uses_bins: its stock is kept by bin (shelf, rack)."""

    __tablename__ = "locations"
    __table_args__ = (UniqueConstraint("org_id", "code", name="uq_locations_org_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(String(300))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    uses_bins: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Bin(Base):
    """A shelf or rack in a location."""

    __tablename__ = "bins"
    __table_args__ = (UniqueConstraint("location_id", "code", name="uq_bins_location_code"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    location_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ItemStock(Base):
    """How many of a product are at a location (and bin: empty when the location does not use bins). The product's
    on_hand is the sum of these; its value and average cost are the product's, wherever it is."""

    __tablename__ = "item_stock"
    __table_args__ = (UniqueConstraint("item_id", "location_id", "bin", name="uq_item_stock_item_location_bin"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"), index=True)
    location_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), index=True)
    bin: Mapped[str] = mapped_column(String(20), default="", server_default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0, server_default="0")


# ---------- manufacturing ----------

class Bom(Base):
    """A bill of materials: what it takes to make output_quantity of a product (its components, and the labour and
    overhead of one batch)."""

    __tablename__ = "boms"
    __table_args__ = (UniqueConstraint("org_id", "item_id", name="uq_boms_org_item"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="CASCADE"))
    output_quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=1)
    labour_cost: Mapped[int] = mapped_column(BigInteger, default=0)
    overhead_cost: Mapped[int] = mapped_column(BigInteger, default=0)
    notes: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    lines: Mapped[list["BomLine"]] = relationship(order_by="BomLine.position", cascade="all, delete-orphan")


class BomLine(Base):
    __tablename__ = "bom_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    bom_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("boms.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    scrap_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)


class ProductionOrder(Base):
    """Making a product: planned, released (to the floor), finished (components out of stock at their average cost,
    the product in at that cost plus labour and overhead), or cancelled. components: what it takes, copied from the
    bill of materials when it was planned ([{item_id, name, quantity}])."""

    __tablename__ = "production_orders"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_production_orders_org_number"),
                      CheckConstraint("status IN ('planned', 'released', 'finished', 'cancelled')", name="status_known"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("items.id", ondelete="RESTRICT"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    finished_on: Mapped[date | None] = mapped_column(Date)
    date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="planned")
    components: Mapped[list] = mapped_column(JSONB, default=list)
    labour_cost: Mapped[int] = mapped_column(BigInteger, default=0)
    overhead_cost: Mapped[int] = mapped_column(BigInteger, default=0)
    produced: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0)
    consumed_value: Mapped[int] = mapped_column(BigInteger, default=0)
    output_value: Mapped[int] = mapped_column(BigInteger, default=0)
    journal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    notes: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# ---------- service management ----------

class ServiceItem(Base):
    """Something of a customer's that the business services (a generator, a vehicle, a printer), with its warranty."""

    __tablename__ = "service_items"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(160))
    serial: Mapped[str | None] = mapped_column(String(80))
    warranty_until: Mapped[date | None] = mapped_column(Date)
    place: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    contact: Mapped[Contact] = relationship()


class ServiceContract(Base):
    """A service contract with a customer: a price each period (invoiced when due), covering labour and/or parts for
    its service items (all the customer's when none are named)."""

    __tablename__ = "service_contracts"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_service_contracts_org_number"),
                      CheckConstraint("status IN ('active', 'ended', 'cancelled')", name="status_known"),
                      CheckConstraint("period IN ('monthly', 'quarterly', 'yearly')", name="period_known"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    description: Mapped[str] = mapped_column(String(300))
    starts: Mapped[date] = mapped_column(Date)
    ends: Mapped[date | None] = mapped_column(Date)
    period: Mapped[str] = mapped_column(String(9), default="monthly")
    price: Mapped[int] = mapped_column(BigInteger)
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rates.id", ondelete="SET NULL"))
    next_invoice: Mapped[date | None] = mapped_column(Date)
    covers_labour: Mapped[bool] = mapped_column(Boolean, default=True)
    covers_parts: Mapped[bool] = mapped_column(Boolean, default=False)
    item_ids: Mapped[list] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(9), default="active")
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    contact: Mapped[Contact] = relationship()


class ServiceOrder(Base):
    """A repair or visit: open, in progress, finished (parts out of stock), invoiced, or cancelled. covered: by a
    warranty or a contract (what they cover is not billed)."""

    __tablename__ = "service_orders"
    __table_args__ = (UniqueConstraint("org_id", "number", name="uq_service_orders_org_number"),
                      CheckConstraint("status IN ('open', 'in_progress', 'finished', 'invoiced', 'cancelled')", name="status_known"),
                      CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="priority_known"))

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    contact_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contacts.id", ondelete="RESTRICT"), index=True)
    service_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_items.id", ondelete="SET NULL"))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("service_contracts.id", ondelete="SET NULL"))
    location_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("locations.id", ondelete="SET NULL"))
    due_date: Mapped[date | None] = mapped_column(Date)
    date: Mapped[date] = mapped_column(Date)
    problem: Mapped[str] = mapped_column(String(1000))
    resolution: Mapped[str | None] = mapped_column(String(1000))
    priority: Mapped[str] = mapped_column(String(6), default="normal")
    status: Mapped[str] = mapped_column(String(11), default="open")
    assigned_to: Mapped[str | None] = mapped_column(String(254))
    covered: Mapped[str | None] = mapped_column(String(8))
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    journal_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    contact: Mapped[Contact] = relationship()
    lines: Mapped[list["ServiceOrderLine"]] = relationship(order_by="ServiceOrderLine.position", cascade="all, delete-orphan")


class ServiceOrderLine(_Line, Base):
    """labour, part (a product: out of stock when the order is finished) or other; billable: on the invoice."""

    __tablename__ = "service_order_lines"

    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("service_orders.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(6), default="labour")
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))
    tax_rate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tax_rates.id", ondelete="SET NULL"))
    billable: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------- webhooks ----------

WEBHOOK_EVENTS = (
    "invoice.approved", "invoice.voided", "invoice.sent", "payment.received", "bill.approved", "bill.voided", "payment.made",
    "payment.undone", "quote.sent", "quote.accepted", "quote.declined", "sales_order.saved", "purchase_order.open",
    "purchase_order.received", "stock.low", "stock.adjusted", "stock.transferred", "production.finished",
    "service_order.finished", "service_order.invoiced", "approval.asked", "approval.approved", "approval.sent_back",
    "contact.saved", "books.closed", "journal.added",
)


class Webhook(Base):
    """An address told about changes as they happen (a signed POST): the events it wants, or all."""

    __tablename__ = "webhooks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(500))
    secret: Mapped[str] = mapped_column(String(64))
    events: Mapped[list] = mapped_column(JSONB, default=list)  # empty: every event
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)  # in a row
    last_status: Mapped[int | None] = mapped_column(Integer)
    last_sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditEntry(Base):
    """Who did what, when: documents posted, paid and voided, journals, accounts and settings changed."""

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    who_email: Mapped[str] = mapped_column(String(254))
    who_name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(200))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)


class EmailLog(Base):
    """Every email sent, by key: the same key never goes out twice."""

    __tablename__ = "email_log"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


from sqlalchemy import Index as _Index  # noqa: E402
from sqlalchemy import text as _sql_text  # noqa: E402


class OutboxEvent(Base):
    """An event for the other Nezal applications, saved with the change it tells about; the events worker sends it.
    Not limited to one business (the worker sends every business's events), and never shown in the app."""

    __tablename__ = "outbox_events"
    __table_args__ = (_Index("ix_outbox_events_unsent", "created_at", postgresql_where=_sql_text("sent_at IS NULL")),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(60))
    org_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class WebhookDelivery(Base):
    """One event for one webhook: pending (tried again later after a failure), sent, or failed (gave up). Like the
    outbox, the sender reads every business's (not limited by row-level security)."""

    __tablename__ = "webhook_deliveries"
    __table_args__ = (_Index("ix_webhook_deliveries_pending", "next_try_at", postgresql_where=_sql_text("status = 'pending'")),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    webhook_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("webhooks.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(8), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_try_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    response_code: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ProcessedEvent(Base):
    """An event from another application that was handled: one that arrives again is ignored."""

    __tablename__ = "processed_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
