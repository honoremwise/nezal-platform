"""Identity data: people, the businesses (tenants) they belong to, and their sign-in state."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    String,
    TypeDecorator,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import Index
from sqlalchemy import text as sql_text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

BUSINESS_TYPES = ("pharmacy", "supermarket", "restaurant", "university", "other")
ROLES = ("owner", "admin", "member")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """Always timezone-aware UTC in Python, whatever the database returns."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None:
            if value.tzinfo is None:
                raise ValueError("naive datetime")
            value = value.astimezone(timezone.utc)
        return value

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(255))
    locale: Mapped[str] = mapped_column(String(5), default="en")
    theme: Mapped[str] = mapped_column(String(5), default="dark", server_default="dark")  # dark or light, in every app
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Nezal staff who set up companies, applications and prices.
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # An authenticator app (optional): its secret, encrypted; when it was added; the last code's time step used.
    totp_secret: Mapped[str | None] = mapped_column(String(200))
    totp_added_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    totp_last_step: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    memberships: Mapped[list["Membership"]] = relationship(back_populates="user")


class Organization(Base):
    """A customer business: the tenant every Nezal product keys its data on."""

    __tablename__ = "organizations"
    __table_args__ = (
        CheckConstraint(
            "business_type IN ('pharmacy', 'supermarket', 'restaurant', 'university', 'other')",
            name="business_type_known",
        ),
        CheckConstraint("status IN ('active', 'suspended')", name="status_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(160))
    # Short name used in addresses: pos.<slug>.nezal.com
    slug: Mapped[str] = mapped_column(String(32), unique=True)
    business_type: Mapped[str] = mapped_column(String(20))
    country: Mapped[str] = mapped_column(String(2))
    # Suspended: nobody can open its applications until a super admin restores it.
    status: Mapped[str] = mapped_column(String(20), default="active")
    # Billing: the next payment is due at this time (end of the trial or of the paid month).
    # Empty = not billed automatically.
    billing_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Set when an invoice stays unpaid past the grace period; cleared when payment is confirmed.
    locked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # The company's time zone: calendar times are entered and shown in it.
    timezone: Mapped[str] = mapped_column(String(40), default="Africa/Kigali", server_default="Africa/Kigali")
    # Printed on its invoices ("Bill to"); set by a super admin.
    tin: Mapped[str | None] = mapped_column(String(20))
    billing_address: Mapped[str | None] = mapped_column(String(300))
    # The company profile, shared with every application (invoices, payslips, receipts): edited here only.
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    payment_details: Mapped[str | None] = mapped_column(String(500))  # how to pay the company: bank account, MoMo code
    # A company group: this company's figures are consolidated in the parent company's reports (Nezal Finance). Set by
    # someone who owns both; one level only.
    group_parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    subscriptions: Mapped[list["Subscription"]] = relationship(back_populates="organization")
    members: Mapped[list["Membership"]] = relationship(viewonly=True)

    @property
    def staff(self) -> list["Membership"]:
        """The people who work there (billed per user); students of a university are not counted."""
        return [m for m in self.members if m.role != "student"]

    @property
    def is_open(self) -> bool:
        """Its people may use its applications: not suspended and not locked for an unpaid invoice."""
        return self.status == "active" and self.locked_at is None

    def can_use(self, application_code: str, now: datetime | None = None) -> bool:
        if not self.is_open:
            return False
        return any(s.application_code == application_code and s.is_current(now) for s in self.subscriptions)

    def current_applications(self, now: datetime | None = None) -> list[str]:
        if not self.is_open:
            return []
        return sorted(s.application_code for s in self.subscriptions if s.is_current(now))

    def paid_for(self, application_code: str, now: datetime | None = None) -> bool:
        """Whether the company pays for this application: subscribed, past any free trial, and not behind on payment.
        (POS lets paying customers hide the "Nezal POS" line at the bottom of their documents.)"""
        now = now or utcnow()
        return any(s.application_code == application_code and s.status == "active"
                   and (s.free_until is None or s.free_until <= now) for s in self.subscriptions)


class Application(Base):
    """A Nezal application a business can subscribe to (pos, hr, ...)."""

    __tablename__ = "applications"

    code: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    # Shown on the public page and offered to companies. Set by super admins.
    available: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str | None] = mapped_column(String(300))

    plans: Mapped[list["PricePlan"]] = relationship(back_populates="application", order_by="PricePlan.position")


SUBSCRIPTION_STATUSES = ("trial", "active", "past_due", "cancelled")


class Subscription(Base):
    """One business paying for (or trying) one application."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("organization_id", "application_code", name="uq_subscriptions_org_app"),
        CheckConstraint(
            "status IN ('trial', 'active', 'past_due', 'cancelled')", name="status_known"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    application_code: Mapped[str] = mapped_column(ForeignKey("applications.code"))
    status: Mapped[str] = mapped_column(String(20))
    plan: Mapped[str] = mapped_column(String(30), default="standard")
    price_plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("price_plans.id", ondelete="SET NULL"))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # End of the trial or of the paid period; empty = open-ended.
    ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # An application an owner added later: not billed for a month that starts before this date.
    free_until: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="subscriptions")
    application: Mapped[Application] = relationship()
    price_plan: Mapped["PricePlan | None"] = relationship()

    def is_current(self, now: datetime | None = None) -> bool:
        now = now or utcnow()
        # past_due keeps working during the grace period up to ends_at; cancelled never does.
        if self.status not in ("trial", "active", "past_due"):
            return False
        return self.ends_at is None or self.ends_at > now


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "organization_id", name="uq_memberships_user_org"),
        CheckConstraint("role IN ('owner', 'admin', 'member', 'student')", name="role_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    # Applications this person may open, e.g. "hr:manager,pos" (":manager": they manage that
    # application, like an administrator, but only there). Owners can open every application.
    applications: Mapped[str] = mapped_column(String(300), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    user: Mapped[User] = relationship(back_populates="memberships")

    @property
    def application_codes(self) -> set[str]:
        return {entry.split(":")[0] for entry in self.applications.split(",") if entry}

    @property
    def managed_codes(self) -> set[str]:
        return {entry.split(":")[0] for entry in self.applications.split(",") if entry.endswith(":manager")}

    def allows(self, application_code: str) -> bool:
        """Whether this person may open the application (when the business has it). Everyone may open
        self-service applications such as HR, for their own information."""
        from .catalog import SELF_SERVICE

        if self.role == "student":  # students open their university's Campus portal only
            return application_code == "campus"
        return self.role == "owner" or application_code in self.application_codes or application_code in SELF_SERVICE

    def app_role(self, application_code: str) -> str:
        """'manager' (owners, administrators, and staff made manager of this application), 'student', or 'staff'."""
        if self.role == "student":
            return "student"
        if self.role in ("owner", "admin") or application_code in self.managed_codes:
            return "manager"
        return "staff"
    organization: Mapped[Organization] = relationship()


class LoginChallenge(Base):
    """The second step of signing in: a 6-digit code emailed (only its keyed hash is stored), or a code from the
    person's authenticator app (method "app": nothing is sent)."""

    __tablename__ = "login_challenges"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(8), default="email", server_default="email")
    remember: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PasswordReset(Base):
    __tablename__ = "password_resets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserSession(Base):
    """A signed-in browser. The cookie holds a random token; only its hash is stored."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_agent: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    user: Mapped[User] = relationship()
    organization: Mapped[Organization | None] = relationship()


class OAuthClient(Base):
    """A product web app that signs people in through this service (OpenID Connect)."""

    __tablename__ = "oauth_clients"

    client_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    application_code: Mapped[str] = mapped_column(ForeignKey("applications.code"))
    # e.g. "{scheme}://pos.{org}.{domain}/auth/callback"
    redirect_uri_template: Mapped[str] = mapped_column(String(255))


class AuthorizationCode(Base):
    """Short-lived, single-use code handed to a product after sign-in; only its hash is stored."""

    __tablename__ = "authorization_codes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("oauth_clients.client_id"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))
    redirect_uri: Mapped[str] = mapped_column(String(500))
    code_challenge: Mapped[str] = mapped_column(String(128))
    nonce: Mapped[str | None] = mapped_column(String(255))
    # When the person last typed their password (the sign-in session's start), for the auth_time claim.
    auth_time: Mapped[datetime | None] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


PRICING_MODELS = ("per_business", "per_user_range")


class PricePlan(Base):
    """A public price for one application: either one price per business, or prices by number of users."""

    __tablename__ = "price_plans"
    __table_args__ = (
        CheckConstraint("model IN ('per_business', 'per_user_range')", name="model_known"),
        CheckConstraint("period IN ('month', 'year')", name="period_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    application_code: Mapped[str] = mapped_column(ForeignKey("applications.code"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3), default="RWF")
    period: Mapped[str] = mapped_column(String(10), default="month")
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates="plans")
    tiers: Mapped[list["PriceTier"]] = relationship(
        back_populates="plan", order_by="PriceTier.min_users", cascade="all, delete-orphan"
    )

    def price_for(self, users: int) -> int | None:
        """Total price for a business with this many users.

        per_business: the single amount, whatever the number of users.
        per_user_range: each amount is a price per user, charged like tax brackets: users in
        the first range at the first price, the users beyond it at the next price, and so on.
        E.g. 1-10 at 10,000 and 11+ at 8,000: 15 users = 10 x 10,000 + 5 x 8,000 = 140,000.
        """
        if not self.tiers:
            return None
        if self.model == "per_business":
            return self.tiers[0].amount
        total = 0
        for tier in self.tiers:
            if users < tier.min_users:
                break
            top = users if tier.max_users is None else min(users, tier.max_users)
            total += (top - tier.min_users + 1) * tier.amount
        return total


class PriceTier(Base):
    """One price line. A per-business plan has a single line for any number of users."""

    __tablename__ = "price_tiers"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        CheckConstraint("min_users >= 1", name="min_users_positive"),
        CheckConstraint("max_users IS NULL OR max_users >= min_users", name="range_ordered"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("price_plans.id", ondelete="CASCADE"), index=True)
    min_users: Mapped[int] = mapped_column(Integer, default=1)
    max_users: Mapped[int | None] = mapped_column(Integer)  # empty = no upper limit
    amount: Mapped[int] = mapped_column(Integer)  # whole currency units (RWF has no cents)

    plan: Mapped[PricePlan] = relationship(back_populates="tiers")


class Invitation(Base):
    """An emailed link to join a business (the owner first, staff later). Only its hash is stored."""

    __tablename__ = "invitations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(254))
    full_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))
    applications: Mapped[str] = mapped_column(String(300), default="", server_default="")  # given on joining
    invited_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    organization: Mapped[Organization] = relationship()


class AccessRequest(Base):
    """Someone asking Nezal for access from the public form."""

    __tablename__ = "access_requests"
    __table_args__ = (CheckConstraint("status IN ('new', 'set_up', 'declined')", name="status_known"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    full_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str | None] = mapped_column(String(32))
    business_name: Mapped[str] = mapped_column(String(160))
    business_type: Mapped[str] = mapped_column(String(20))
    country: Mapped[str] = mapped_column(String(2))
    tin: Mapped[str | None] = mapped_column(String(20))  # taxpayer identification number (RRA, 9 digits in Rwanda)
    applications: Mapped[str] = mapped_column(String(200))  # comma-separated codes
    users: Mapped[int | None] = mapped_column(Integer)
    message: Mapped[str | None] = mapped_column(String(1000))
    locale: Mapped[str] = mapped_column(String(5), default="en")
    status: Mapped[str] = mapped_column(String(20), default="new")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class AuditLog(Base):
    """Who changed what in the admin area."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60))
    target: Mapped[str] = mapped_column(String(120))
    details: Mapped[str | None] = mapped_column(String(2000))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class Invoice(Base):
    """One company's bill for one month, covering all its applications (one per currency)."""

    __tablename__ = "invoices"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'paid', 'void')", name="status_known"),
        CheckConstraint("total >= 0", name="total_not_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    number: Mapped[str] = mapped_column(String(20), unique=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    # The month it pays for; payment is due at the start of it.
    period_start: Mapped[datetime] = mapped_column(UTCDateTime)
    period_end: Mapped[datetime] = mapped_column(UTCDateTime)
    due_at: Mapped[datetime] = mapped_column(UTCDateTime)
    currency: Mapped[str] = mapped_column(String(3))
    total: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default="open")
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    overdue_notice_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paid_reference: Mapped[str | None] = mapped_column(String(120))
    confirmed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    organization: Mapped[Organization] = relationship()
    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.position"
    )

    def lock_at(self, grace_days: int) -> datetime:
        from datetime import timedelta

        return self.due_at + timedelta(days=grace_days)


class InvoiceLine(Base):
    """One application on an invoice."""

    __tablename__ = "invoice_lines"
    __table_args__ = (CheckConstraint("amount >= 0", name="amount_not_negative"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    invoice_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("invoices.id", ondelete="CASCADE"), index=True)
    application_code: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(String(200))
    users: Mapped[int] = mapped_column(Integer)
    amount: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class PayrollRateSet(Base):
    """Payroll rates set by Nezal super admins, from a date (PAYE bands and RSSB contributions).

    The HR application reads them; each payslip keeps a copy of the rates it was worked out with.
    Rates are fractions: 0.06 is 6%.
    """

    __tablename__ = "payroll_rate_sets"
    __table_args__ = (UniqueConstraint("country", "starts_on", name="uq_payroll_rate_sets_country_starts_on"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    country: Mapped[str] = mapped_column(String(2), default="RW")
    starts_on: Mapped[date] = mapped_column(Date)
    # [[upper limit per month or null for the last band, "rate"], ...]
    paye_bands: Mapped[list] = mapped_column(JSONB)
    pension_ee: Mapped[str] = mapped_column(String(8))
    pension_er: Mapped[str] = mapped_column(String(8))
    maternity_ee: Mapped[str] = mapped_column(String(8))
    maternity_er: Mapped[str] = mapped_column(String(8))
    hazards: Mapped[str] = mapped_column(String(8))
    cbhi: Mapped[str] = mapped_column(String(8))
    # Rules of countries that do not fit the columns above (US: FICA, FUTA, federal withholding tables).
    rules: Mapped[dict | None] = mapped_column(JSONB)
    note: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    def as_dict(self) -> dict:
        if self.country != "RW":
            return {"country": self.country, "starts_on": self.starts_on.isoformat(), "rules": self.rules, "note": self.note}
        return {"country": self.country, "starts_on": self.starts_on.isoformat(), "paye_bands": self.paye_bands,
                "pension_ee": self.pension_ee, "pension_er": self.pension_er, "maternity_ee": self.maternity_ee,
                "maternity_er": self.maternity_er, "hazards": self.hazards, "cbhi": self.cbhi, "note": self.note}


class SalaryScale(Base):
    """A salary scale kept by Nezal super admins (e.g. Rwanda public service): its levels with their index.
    Each company sets the index value it pays (pay of one index point); the one here is only a suggestion."""

    __tablename__ = "salary_scales"
    __table_args__ = (
        UniqueConstraint("country", "name", name="uq_salary_scales_country_name"),
        CheckConstraint("index_value > 0", name="index_value_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    country: Mapped[str] = mapped_column(String(2))
    name: Mapped[str] = mapped_column(String(120))
    index_value: Mapped[int | None] = mapped_column(Integer)  # suggested; in the country's smallest currency unit
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(String(300))
    updated_by: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    levels: Mapped[list["ScaleLevel"]] = relationship(cascade="all, delete-orphan", order_by="ScaleLevel.position")

    def as_dict(self) -> dict:
        return {"id": str(self.id), "country": self.country, "name": self.name,
                "is_active": self.is_active, "levels": [{"level": lv.level, "index": lv.index} for lv in self.levels]}


class ScaleLevel(Base):
    __tablename__ = "scale_levels"
    __table_args__ = (
        UniqueConstraint("scale_id", "level", name="uq_scale_levels_scale_level"),
        CheckConstraint("index > 0", name="index_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    scale_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("salary_scales.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(20))
    index: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)


class InvoiceDesign(Base):
    """How Nezal's invoices to companies look (one row, designed by super admins), and Nezal's logo on them."""

    __tablename__ = "invoice_design"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    design: Mapped[dict] = mapped_column(JSONB, default=dict)
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    logo_type: Mapped[str | None] = mapped_column(String(10))
    logo_version: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    updated_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


MEETING_KINDS = ("none", "nezal", "link")
RESPONSES = ("pending", "yes", "maybe", "no")


class CalendarEvent(Base):
    """A meeting or appointment in a company's shared calendar. Only its guests see it."""

    __tablename__ = "calendar_events"
    __table_args__ = (
        CheckConstraint("meeting IN ('none', 'nezal', 'link')", name="meeting_known"),
        CheckConstraint("ends_at > starts_at", name="ends_after_start"),
        CheckConstraint("remind_minutes >= 0 AND remind_minutes <= 10080", name="remind_range"),
        UniqueConstraint("organization_id", "source", "source_key", name="uq_calendar_events_source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    organizer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(String(2000))
    location: Mapped[str | None] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    ends_at: Mapped[datetime] = mapped_column(UTCDateTime)
    # none; nezal: a private room on Nezal's meeting server; link: a Google Meet, Zoom or Teams link
    meeting: Mapped[str] = mapped_column(String(8), default="none")
    meeting_url: Mapped[str | None] = mapped_column(String(500))
    room: Mapped[str] = mapped_column(String(40), unique=True)
    # Put here by a Nezal application (approved leave in HR, a ticket's deadline in Service Desk): shown, not edited
    # here; `link` opens it in that application. Unique per company and source.
    source: Mapped[str | None] = mapped_column(String(12))
    source_key: Mapped[str | None] = mapped_column(String(120))
    link: Mapped[str | None] = mapped_column(String(500))
    all_day: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    remind_minutes: Mapped[int] = mapped_column(Integer, default=10)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    organization: Mapped["Organization"] = relationship()
    organizer: Mapped["User | None"] = relationship()
    guests: Mapped[list["EventGuest"]] = relationship(back_populates="event", cascade="all, delete-orphan")


class EventGuest(Base):
    """Someone invited to an event (the organiser too), their answer, and which reminders they had."""

    __tablename__ = "event_guests"
    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_event_guests_event_user"),
        CheckConstraint("response IN ('pending', 'yes', 'maybe', 'no')", name="response_known"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("calendar_events.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    response: Mapped[str] = mapped_column(String(8), default="pending")
    responded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    reminded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # reminder email sent
    seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # reminder closed in an app

    event: Mapped[CalendarEvent] = relationship(back_populates="guests")
    user: Mapped["User"] = relationship()


class PushDevice(Base):
    """A browser where someone turned on calendar reminders (Web Push): where to send them, and its keys."""

    __tablename__ = "push_devices"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class OutboxEvent(Base):
    """An event for the other Nezal applications, saved with the change it tells about; the events worker sends it."""

    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_events_unsent", "created_at", postgresql_where=sql_text("sent_at IS NULL")),)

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
