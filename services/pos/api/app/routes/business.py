"""/api/business: this business's details on receipts (TIN, address, phone, header and footer)."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import Business
from .api import _clean, problem, tenant_db

router = APIRouter(prefix="/api/business")


def business_out(b: Business) -> dict:
    return {"id": str(b.id), "name": b.name, "slug": b.slug, "currency": b.currency, "tin": b.tin,
            "vat_registered": b.vat_registered, "address": b.address, "phone": b.phone,
            "receipt_header": b.receipt_header, "receipt_footer": b.receipt_footer}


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


@router.put("")
def update_business(data: BusinessIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    business = db.get(Business, person.org_id)
    if business is None:
        raise problem(404, "not_found")
    tin = "".join(ch for ch in (data.tin or "") if ch.isdigit()) or None
    if tin is not None and len(tin) != 9:
        raise problem(422, "tin_format", "tin")  # Rwanda TINs have 9 digits
    business.tin, business.vat_registered = tin, data.vat_registered
    business.address, business.phone = _clean(data.address), _clean(data.phone)
    business.receipt_header, business.receipt_footer = _clean(data.receipt_header), _clean(data.receipt_footer)
    db.commit()
    return business_out(business)
