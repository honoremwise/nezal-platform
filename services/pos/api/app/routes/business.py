"""/api/business: this business's details on receipts (TIN, address, phone, header and footer), how its
receipts and A4 invoices look, and its logo."""

from typing import Literal

from fastapi import APIRouter, Depends, Request, Response

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from .. import designs
from ..models import Business
from .api import _clean, problem, tenant_db

router = APIRouter(prefix="/api/business")


def business_out(b: Business) -> dict:
    return {"id": str(b.id), "name": b.name, "slug": b.slug, "currency": b.currency, "tin": b.tin,
            "vat_registered": b.vat_registered, "address": b.address, "phone": b.phone,
            "receipt_header": b.receipt_header, "receipt_footer": b.receipt_footer,
            "insurance_enabled": b.insurance_enabled, "restaurant_enabled": b.restaurant_enabled,
            "scale_enabled": b.scale_enabled, "scale_prefix": b.scale_prefix, "scale_mode": b.scale_mode,
            "designs": designs.all_of(b), "logo_url": f"/api/business/logo?v={b.logo_version}" if b.logo_type else None,
            "plan_paid": b.plan_paid, "hide_tagline": b.hide_tagline, "show_tagline": b.show_tagline}


@router.get("")
def get_business(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    business = db.get(Business, person.org_id)
    if business is None:
        raise problem(404, "not_found")
    return business_out(business)


class BusinessIn(BaseModel):
    tin: str | None = Field(default=None, max_length=20)
    vat_registered: bool = True
    address: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32)
    receipt_header: str | None = Field(default=None, max_length=300)
    receipt_footer: str | None = Field(default=None, max_length=300)
    insurance_enabled: bool = False
    restaurant_enabled: bool = False
    scale_enabled: bool = False
    scale_prefix: str = Field(default="2", pattern=r"^[0-9]{1,2}$")
    scale_mode: Literal["weight", "price"] = "weight"


@router.put("")
def update_business(data: BusinessIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    business = db.get(Business, person.org_id)
    if business is None:
        raise problem(404, "not_found")
    tin = "".join(ch for ch in (data.tin or "") if ch.isdigit()) or None
    if tin is not None and len(tin) != 9:
        raise problem(422, "tin_format", "tin")  # Rwanda TINs have 9 digits
    # The TIN, address and phone are shared by every Nezal application: changed here by an owner or administrator
    # only, and sent to the Nezal account, which passes them on.
    shared = {"tin": tin, "address": _clean(data.address), "phone": _clean(data.phone)}
    changed = {k: v for k, v in shared.items() if getattr(business, k) != v}
    if changed:
        if person.role not in ("owner", "admin"):
            raise problem(403, "company_owners_only")
        from ..events import record

        record(db, "pos.company.changed", business.id, by=person.email, **changed)
    business.tin, business.vat_registered = tin, data.vat_registered
    business.address, business.phone = _clean(data.address), _clean(data.phone)
    business.receipt_header, business.receipt_footer = _clean(data.receipt_header), _clean(data.receipt_footer)
    business.insurance_enabled, business.restaurant_enabled = data.insurance_enabled, data.restaurant_enabled
    business.scale_enabled, business.scale_prefix, business.scale_mode = data.scale_enabled, data.scale_prefix, data.scale_mode
    db.commit()
    return business_out(business)


class TaglineIn(BaseModel):
    hidden: bool


@router.put("/tagline")
def set_tagline(data: TaglineIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Hide (or show again) the "Nezal POS" line at the bottom of documents: owners and administrators of a company
    that pays for Nezal POS (a company on a trial always shows it)."""
    business = db.get(Business, person.org_id)
    if business is None:
        raise problem(404, "not_found")
    if person.role not in ("owner", "admin"):
        raise problem(403, "company_owners_only")
    business.plan_paid = person.paid  # as the Nezal account says now
    if data.hidden and not business.plan_paid:
        raise problem(409, "tagline_needs_paid_plan")
    business.hide_tagline = data.hidden
    db.commit()
    return business_out(business)


def _mine(person: Person, db: Session) -> Business:
    business = db.get(Business, person.org_id)
    if business is None:
        raise problem(404, "not_found")
    return business


@router.put("/designs/{kind}")
def save_design(kind: Literal["receipt", "invoice"], data: designs.Design, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    business = _mine(person, db)
    business.print_designs = {**(business.print_designs or {}), kind: data.model_dump()}
    db.commit()
    return business_out(business)


@router.delete("/designs/{kind}")
def reset_design(kind: Literal["receipt", "invoice"], person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Back to how it looked before any design."""
    business = _mine(person, db)
    business.print_designs = {k: v for k, v in (business.print_designs or {}).items() if k != kind}
    db.commit()
    return business_out(business)


LOGO_MAX = 300 * 1024
LOGO_TYPES = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",)}


def _logo_type(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((t for t, marks in LOGO_TYPES.items() if any(data.startswith(m) for m in marks)), None)


@router.put("/logo")
async def upload_logo(request: Request, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The logo, sent as the request body: PNG, JPEG or WebP up to 300 KB (no SVG: it can carry scripts)."""
    data = await request.body()
    if not data:
        raise problem(422, "file_empty", "logo")
    if len(data) > LOGO_MAX:
        raise problem(413, "logo_too_big", "logo")
    kind = _logo_type(data)
    if kind is None:
        raise problem(422, "logo_type", "logo")
    business = _mine(person, db)
    business.logo, business.logo_type, business.logo_version = data, kind, (business.logo_version or 0) + 1
    db.commit()
    return business_out(business)


@router.delete("/logo")
def remove_logo(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    business = _mine(person, db)
    business.logo, business.logo_type, business.logo_version = None, None, (business.logo_version or 0) + 1
    db.commit()
    return business_out(business)


@router.get("/logo")
def get_logo(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    business = _mine(person, db)
    if not business.logo_type or business.logo is None:
        raise problem(404, "not_found")
    return Response(business.logo, media_type=business.logo_type, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=86400",
        "Content-Security-Policy": "default-src 'none'; sandbox"})
