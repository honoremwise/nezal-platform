"""Service desk data. Every business's rows carry its Nezal organization id (org_id).

Row-level security in PostgreSQL makes each request see only its own business's rows, in addition to the
org_id filter every query adds.

A business has desks: staff desks (IT, HR, facilities: its employees ask for help) and customer desks
(its customers report problems). Each desk has categories, agents and response targets per priority.
A desk offers request types ("Mission money", "Hotel booking", "Laptop problem"), each with the form the
company designed for it (fields of several kinds, required or not) and, when needed, people who approve it
before the desk works on it. A ticket belongs to one desk; its conversation is a list of messages (replies the requester sees, and
internal notes they do not) and events (status, priority, assignment changes).
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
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

TENANT_TABLES = ("desks", "categories", "agents", "request_types", "tickets", "messages", "articles", "email_log", "attachments",
                 "suppliers", "funding_accounts", "audit_log")
DESK_KINDS = ("staff", "customers")
# approval: waiting for the request type's approvers before the desk works on it; declined: an approver said no;
# changes: an approver asked the requester to change the request, which then goes through the approvals again.
STATUSES = ("approval", "changes", "new", "open", "waiting", "resolved", "closed", "declined")
OPEN_STATUSES = ("approval", "changes", "new", "open", "waiting")
# account: one of the company's funding accounts; supplier: one of its suppliers or beneficiaries (or a name typed);
# items: lines of a description and an amount, with their total worked out.
FIELD_KINDS = ("text", "textarea", "number", "money", "date", "daterange", "select", "checkbox", "email", "phone", "file",
               "account", "supplier", "items")
PAYEE_KINDS = ("supplier", "beneficiary")
PRIORITIES = ("low", "normal", "high", "urgent")
SOURCES = ("portal", "web", "email", "agent", "hr", "pos")
AUDIENCES = ("staff", "customers", "all")

# Minutes to first answer and to resolution, per priority, for a new desk (each desk changes its own).
DEFAULT_TARGETS = {
    "urgent": {"respond": 30, "resolve": 4 * 60},
    "high": {"respond": 2 * 60, "resolve": 8 * 60},
    "normal": {"respond": 8 * 60, "resolve": 3 * 24 * 60},
    "low": {"respond": 24 * 60, "resolve": 7 * 24 * 60},
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always stored and read back as a timezone-aware UTC time."""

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


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class Business(Base):
    """This product's copy of a Nezal organization, refreshed at every sign-in."""

    __tablename__ = "businesses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # the Nezal organization id
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    # Where requesters' email replies should go (the company's support address); empty: no reply address.
    support_email: Mapped[str | None] = mapped_column(String(254))
    emails_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # The public help centre (articles and the contact form for customers).
    portal_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    # Resolved tickets close by themselves after this many days without an answer from the requester.
    auto_close_days: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    ticket_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # last ticket number given
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class Desk(Base):
    __tablename__ = "desks"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_desks_org_name"),
        CheckConstraint("kind IN ('staff', 'customers')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Minutes to first answer and to resolution per priority (see DEFAULT_TARGETS).
    targets: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Emails sent to this desk's address are posted to /api/inbound/email/<inbound_token> by the mail provider.
    inbound_token: Mapped[str] = mapped_column(String(43), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    categories: Mapped[list["Category"]] = relationship(order_by="Category.name", cascade="all, delete-orphan")
    agents: Mapped[list["Agent"]] = relationship(order_by="Agent.name", cascade="all, delete-orphan")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("desk_id", "name", name="uq_categories_desk_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    desk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("desks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Agent(Base):
    """Someone who works a desk's tickets; leads also get the escalations and see the desk's reports."""

    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("desk_id", "email", name="uq_agents_desk_email"),
        CheckConstraint("role IN ('agent', 'lead')", name="role_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    desk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("desks.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254))  # lower case: their Nezal account's email
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(5), default="agent")


class RequestType(Base):
    """What can be asked of a desk, with its own form. fields: [{"key": "destination", "label": "Destination",
    "kind": "text", "required": true, "help": "...", "options": ["Bus", "Car"] (select), "currency": "RWF" (money)}].
    approvers: [{"email": "...", "name": "..."}], in order; each approves before the next is asked."""

    __tablename__ = "request_types"
    __table_args__ = (UniqueConstraint("desk_id", "name", name="uq_request_types_desk_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    desk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("desks.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(300))
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    priority: Mapped[str] = mapped_column(String(7), default="normal")  # the priority its tickets start with
    fields: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    approvers: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("org_id", "number", name="uq_tickets_org_number"),
        CheckConstraint("status IN ('approval', 'changes', 'new', 'open', 'waiting', 'resolved', 'closed', 'declined')",
                        name="status_known"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="priority_known"),
        CheckConstraint("rating IS NULL OR rating BETWEEN 1 AND 5", name="rating_range"),
        Index("ix_tickets_org_status", "org_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    desk_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("desks.id", ondelete="RESTRICT"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    type_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("request_types.id", ondelete="SET NULL"))
    # The form as it was filled in: [{"key", "label", "kind", "value"}] (labels kept, as the form may change later).
    answers: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    # [{"email", "name", "decision": "approved"|"declined"|"changes"|None, "at", "note"}], in order.
    approvals: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]")
    subject: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(9), default="new")
    priority: Mapped[str] = mapped_column(String(7), default="normal")
    source: Mapped[str] = mapped_column(String(10), default="portal")
    # Where a request raised from another Nezal application came from: {"app": "hr", "page": "/payroll"}.
    context: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    requester_email: Mapped[str] = mapped_column(String(254), index=True)  # lower case
    requester_name: Mapped[str] = mapped_column(String(120))
    requester_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # a Nezal account (staff); none for customers
    assignee_email: Mapped[str | None] = mapped_column(String(254), index=True)
    assignee_name: Mapped[str | None] = mapped_column(String(120))
    # The secret in the link a requester follows to read and answer without signing in.
    token: Mapped[str] = mapped_column(String(43), unique=True)
    respond_by: Mapped[datetime] = mapped_column(UTCDateTime)
    resolve_by: Mapped[datetime] = mapped_column(UTCDateTime)
    first_response_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    respond_breached: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    resolve_breached: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    paused_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # waiting on the requester: the clock stops
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    rating: Mapped[int | None] = mapped_column(Integer)
    rating_comment: Mapped[str | None] = mapped_column(String(500))
    # Payment requests: {"duplicates": [numbers of requests that look like the same payment],
    #  "paid": {"on", "reference", "method", "by", "at"}} once finance paid it.
    payment: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    desk: Mapped[Desk] = relationship()
    category: Mapped[Category | None] = relationship()
    type: Mapped[RequestType | None] = relationship()
    messages: Mapped[list["Message"]] = relationship(order_by="Message.created_at", cascade="all, delete-orphan",
                                                     back_populates="ticket")


class Message(Base):
    """reply: the requester sees it. note: agents only. event: what changed (status, priority, assignment)."""

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("kind IN ('reply', 'note', 'event')", name="kind_known"),
        CheckConstraint("author_kind IN ('requester', 'agent', 'system')", name="author_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    ticket_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(5))
    author_kind: Mapped[str] = mapped_column(String(9))
    author_name: Mapped[str] = mapped_column(String(120))
    author_email: Mapped[str | None] = mapped_column(String(254))
    body: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(4), default="text", server_default="text")  # text, or html (cleaned)
    via: Mapped[str] = mapped_column(String(10), default="web")  # web or email
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    ticket: Mapped[Ticket] = relationship(back_populates="messages")


class Article(Base):
    """A help article: staff articles in the staff portal, customer articles in the public help centre."""

    __tablename__ = "articles"
    __table_args__ = (
        CheckConstraint("audience IN ('staff', 'customers', 'all')", name="audience_known"),
        CheckConstraint("status IN ('draft', 'published')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    desk_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("desks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    audience: Mapped[str] = mapped_column(String(9), default="all")
    status: Mapped[str] = mapped_column(String(9), default="draft")
    views: Mapped[int] = mapped_column(Integer, default=0)
    helpful: Mapped[int] = mapped_column(Integer, default=0)
    not_helpful: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class EmailLog(Base):
    """Every email sent, by key: the same key never goes out twice (warnings, escalations)."""

    __tablename__ = "email_log"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_email_log_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(40))
    to: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Attachment(Base):
    """A file added to a request: a screenshot, a price quotation, a receipt. Uploaded first (with a claim, a secret
    only the uploader's browser holds), then joined to the ticket, or to one of its messages, when that is sent.
    Files never joined are removed by the worker after a day."""

    __tablename__ = "attachments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    field_key: Mapped[str | None] = mapped_column(String(40))  # the form field it answers, if any
    claim: Mapped[str] = mapped_column(String(43))
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[str] = mapped_column(String(254))  # an email, or "public" from the help centre
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)



class Notice(Base):
    """A bell notice for one person (by email), made with the email about the same thing: a reply, an
    assignment, an approval to give, a deadline. Shown in the app even when the company turned emails off."""

    __tablename__ = "notices"
    __table_args__ = (UniqueConstraint("org_id", "key", name="uq_notices_org_key"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    ticket_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Supplier(Base):
    """Someone the company pays: a supplier (a business) or a beneficiary (a person), with where they are paid.
    Chosen on payment requests; added one by one or uploaded from a spreadsheet."""

    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint("org_id", "name", name="uq_suppliers_org_name"),
        CheckConstraint("kind IN ('supplier', 'beneficiary')", name="kind_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(11), default="supplier")
    bank_name: Mapped[str | None] = mapped_column(String(120))
    account_number: Mapped[str | None] = mapped_column(String(60))
    momo_number: Mapped[str | None] = mapped_column(String(20))
    tin: Mapped[str | None] = mapped_column(String(30))  # tax number
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    notes: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    linked: Mapped[str | None] = mapped_column(String(60), index=True)  # "hr:<employee id>": kept up to date by Nezal HR
    # New payment details waiting for a second person ({"bank_name", "account_number", "momo_number"}): until then
    # payments go to the details already confirmed. pending_by: who asked for the change (cannot confirm it).
    pending: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    pending_by: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class FundingAccount(Base):
    """An account money is paid from (a bank account, petty cash, a project's budget line): the source of funds."""

    __tablename__ = "funding_accounts"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_funding_accounts_org_name"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    number: Mapped[str | None] = mapped_column(String(60))
    currency: Mapped[str] = mapped_column(String(3), default="RWF")
    # The year's budget of this account (empty: none): spent and committed payments are counted against it.
    budget: Mapped[int | None] = mapped_column(BigInteger)
    budget_year: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditEntry(Base):
    """Who changed what, when: suppliers and their payment details, funding accounts, payments made, forms and
    approval workflows. Only added to, never changed."""

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    who_email: Mapped[str] = mapped_column(String(254))
    who_name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(200))
    detail: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")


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


class ProcessedEvent(Base):
    """An event from another application that was handled: one that arrives again is ignored."""

    __tablename__ = "processed_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
