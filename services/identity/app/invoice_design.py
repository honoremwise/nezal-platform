"""How Nezal's invoices to companies look, as super admins design them, and what one invoice prints.

The design is a set of choices (paper, colour, font, logo, which sections print and in what order, which
details show, and Nezal's own texts), so every invoice still prints cleanly and always keeps its lines and total.
The same page serves company owners (from their account and the invoice email) and super admins.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import billing
from .config import get_settings
from .models import Invoice, InvoiceDesign, Membership, Organization, User, utcnow

SECTIONS = ("seller", "title", "meta", "customer", "lines", "totals", "status", "notes", "bank", "footer")
SECTION_NAMES = {
    "seller": "Nezal's name and details", "title": "Title", "meta": "Number, period and dates", "customer": "Bill to",
    "lines": "Applications charged", "totals": "Total", "status": "Paid stamp and payment", "notes": "Notes and terms",
    "bank": "How to pay", "footer": "Closing line",
}
ALWAYS = {"lines", "totals"}
DETAILS = ("period", "due", "issued", "users", "customer_tin", "customer_address", "customer_contact")
DETAIL_NAMES = {
    "period": "Period it pays for", "due": "Due date", "issued": "Date sent", "users": "Number of users per application",
    "customer_tin": "Company TIN", "customer_address": "Company address", "customer_contact": "Owner's name and email",
}
PAPERS = {"a4": "A4 page", "a5": "A5 page"}
FONTS = {"sans": "Clean", "serif": "Classic", "mono": "Monospace"}
SIZES = {"small": "Small", "normal": "Normal", "large": "Large"}
ALIGNS = {"left": "On the left", "center": "Centred"}
LOGO_PLACES = {"none": "No logo", "left": "Left", "center": "Above, centred", "right": "Right"}


class Section(BaseModel):
    key: Literal[SECTIONS]  # type: ignore[valid-type]
    show: bool = True


class Design(BaseModel):
    paper: Literal["a4", "a5"] = "a4"
    title: str = Field(default="Invoice", max_length=40)
    accent: str = Field(default="#0B7A5C", pattern=r"^#[0-9a-fA-F]{6}$")
    font: Literal["sans", "serif", "mono"] = "sans"
    size: Literal["small", "normal", "large"] = "normal"
    align: Literal["left", "center"] = "left"
    logo: Literal["none", "left", "center", "right"] = "left"
    sections: list[Section] = Field(default_factory=lambda: [Section(key=k) for k in SECTIONS])
    details: dict[str, bool] = Field(default_factory=lambda: {k: True for k in DETAILS})
    seller: str = Field(default="Nezal", max_length=400)  # name, address, TIN, email of the company sending it
    notes: str = Field(default="", max_length=600)
    bank: str = Field(default="", max_length=400)
    footer_text: str = Field(default="Thank you for working with Nezal.", max_length=300)

    @field_validator("sections")
    @classmethod
    def _every_section_once(cls, value: list[Section]) -> list[Section]:
        keys = [s.key for s in value]
        if len(keys) != len(set(keys)):
            raise ValueError("a section is listed twice")
        out = [Section(key=s.key, show=s.show or s.key in ALWAYS) for s in value]
        return out + [Section(key=k, show=k in ALWAYS) for k in SECTIONS if k not in keys]

    @field_validator("details")
    @classmethod
    def _known_details(cls, value: dict[str, bool]) -> dict[str, bool]:
        if set(value) - set(DETAILS):
            raise ValueError("unknown detail")
        return {k: value.get(k, True) for k in DETAILS}

    @field_validator("title", "seller", "notes", "bank", "footer_text")
    @classmethod
    def _trim(cls, value: str) -> str:
        return "\n".join(line.rstrip() for line in value.replace("\r\n", "\n").strip().split("\n"))


def default() -> dict:
    return Design(bank=get_settings().payment_instructions).model_dump()


def row(db: Session) -> InvoiceDesign | None:
    return db.get(InvoiceDesign, 1)


def current(db: Session) -> dict:
    saved = row(db)
    if saved is None or not saved.design:
        return default()
    return Design.model_validate({**default(), **saved.design}).model_dump()


def from_form(form) -> Design:
    """The designer's fields (also used by the live preview). Raises ValueError when something is wrong."""
    def number(key: str) -> int:
        try:
            return int(form.get(f"pos_{key}") or 99)
        except ValueError:
            return 99
    order = sorted(SECTIONS, key=lambda k: (number(k), SECTIONS.index(k)))
    data = {
        "paper": form.get("paper", "a4"), "title": form.get("title", ""), "accent": form.get("accent", "#0B7A5C"),
        "font": form.get("font", "sans"), "size": form.get("size", "normal"), "align": form.get("align", "left"),
        "logo": form.get("logo", "left"),
        "sections": [{"key": k, "show": form.get(f"show_{k}") == "on"} for k in order],
        "details": {k: form.get(f"detail_{k}") == "on" for k in DETAILS},
        "seller": form.get("seller", ""), "notes": form.get("notes", ""), "bank": form.get("bank", ""),
        "footer_text": form.get("footer_text", ""),
    }
    try:
        return Design.model_validate(data)
    except ValidationError as exc:
        raise ValueError(exc.errors()[0].get("loc", ["design"])[0]) from exc


def save(db: Session, design: Design, user: User) -> None:
    saved = row(db)
    if saved is None:
        saved = InvoiceDesign(id=1, logo_version=0)
        db.add(saved)
    saved.design, saved.updated_by_id = design.model_dump(), user.id


def logo_url(db: Session) -> str | None:
    saved = row(db)
    return f"/invoice-logo?v={saved.logo_version}" if saved is not None and saved.logo_type else None


# ---------- what one invoice prints ----------

@dataclass
class Printed:
    number: str
    status: str
    currency: str
    total: str
    period: str
    due: str
    issued: str
    paid: str | None
    paid_reference: str | None
    lines: list[dict]
    customer_name: str
    customer_tin: str | None = None
    customer_address: str | None = None
    contact: list[str] = field(default_factory=list)


def view(db: Session, invoice: Invoice) -> Printed:
    org: Organization = invoice.organization
    owners = db.execute(
        select(User.full_name, User.email).join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org.id, Membership.role == "owner", User.is_active.is_(True))
        .order_by(User.full_name).limit(2)
    ).all()
    money = lambda amount: billing.money(amount, invoice.currency)  # noqa: E731
    return Printed(
        number=invoice.number, status=invoice.status, currency=invoice.currency, total=money(invoice.total),
        period=f"{billing.show_date(invoice.period_start)} – {billing.show_date(invoice.period_end)}",
        due=billing.show_date(invoice.due_at), issued=billing.show_date(invoice.issued_at),
        paid=billing.show_date(invoice.paid_at) if invoice.paid_at else None, paid_reference=invoice.paid_reference,
        lines=[{"description": line.description, "users": line.users, "amount": money(line.amount)}
               for line in sorted(invoice.lines, key=lambda x: x.position)],
        customer_name=org.name, customer_tin=org.tin, customer_address=org.billing_address,
        contact=[f"{name} · {email}" for name, email in owners],
    )


def sample() -> Printed:
    """For the preview before the first invoice exists."""
    now = utcnow()
    money = lambda amount: billing.money(amount, "RWF")  # noqa: E731
    return Printed(
        number="NZ-0000-00001", status="open", currency="RWF", total=money(85_000),
        period=f"{billing.show_date(now)} – {billing.show_date(now + timedelta(days=30))}",
        due=billing.show_date(now), issued=billing.show_date(now - timedelta(days=5)), paid=None, paid_reference=None,
        lines=[{"description": "Nezal POS · Standard · 6 users", "users": 6, "amount": money(60_000)},
               {"description": "Nezal HR · Starter · 12 users", "users": 12, "amount": money(25_000)}],
        customer_name="Sample Company Ltd", customer_tin="100000000", customer_address="KN 1 Rd, Kigali",
        contact=["Aline Uwase · owner@example.rw"],
    )


def may_see(db: Session, user: User, invoice: Invoice) -> bool:
    """Super admins, and the company's owners and administrators."""
    if user.is_platform_admin:
        return True
    return db.scalar(select(Membership.id).where(
        Membership.organization_id == invoice.organization_id, Membership.user_id == user.id,
        Membership.role.in_(("owner", "admin")))) is not None


LOGO_MAX = 300 * 1024


def logo_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None
