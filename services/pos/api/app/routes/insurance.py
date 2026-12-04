"""/api/insurers and /api/insurance: pharmacy insurance (RSSB, MMI, private insurers) and claims.

- An insurer pays a percent (coverage) of each covered medicine; the patient pays the rest at
  the till. Per product, an insurer can have its own percent (0 = not covered) and its own price.
  An insurer can also cover only the products listed for it.
- Insured sales are claimed in batches (usually a month): draft -> sent -> paid. A sale is
  claimed once; what the insurer pays short of the claim is shown as rejected.
"""

import csv
import io
import uuid
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import ClaimSale, InsuranceClaim, Insurer, InsurerProduct, Product, Sale, utcnow
from ..pricing import TIMEZONE, today
from .api import _clean, _get_product, problem, tenant_db

router = APIRouter(prefix="/api")


# ---------- insurers ----------

class InsurerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    coverage: int = Field(default=85, ge=0, le=100)
    listed_only: bool = False
    tin: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=32)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def insurer_out(i: Insurer) -> dict:
    return {"id": str(i.id), "name": i.name, "coverage": i.coverage, "listed_only": i.listed_only, "tin": i.tin,
            "phone": i.phone, "is_active": i.is_active}


def _insurer(db: Session, person: Person, insurer_id: uuid.UUID) -> Insurer:
    insurer = db.scalar(select(Insurer).where(Insurer.id == insurer_id, Insurer.org_id == person.org_id))
    if insurer is None:
        raise problem(404, "not_found", "insurer_id")
    return insurer


def _name_taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(Insurer.id).where(Insurer.org_id == person.org_id, func.lower(Insurer.name) == name.lower())
    if exclude is not None:
        query = query.where(Insurer.id != exclude)
    return db.scalar(query) is not None


@router.get("/insurers")
def list_insurers(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [insurer_out(i) for i in db.scalars(select(Insurer).where(Insurer.org_id == person.org_id)
                                               .order_by(Insurer.name))]


@router.post("/insurers", status_code=201)
def create_insurer(data: InsurerIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _name_taken(db, person, data.name):
        raise problem(409, "name_taken", "name")
    insurer = Insurer(org_id=person.org_id, name=data.name, coverage=data.coverage, listed_only=data.listed_only,
                      tin=_clean(data.tin), phone=_clean(data.phone), is_active=data.is_active)
    db.add(insurer)
    db.commit()
    return insurer_out(insurer)


@router.patch("/insurers/{insurer_id}")
def update_insurer(insurer_id: uuid.UUID, data: InsurerIn, person: Person = Depends(manager),
                   db: Session = Depends(tenant_db)):
    insurer = _insurer(db, person, insurer_id)
    if _name_taken(db, person, data.name, exclude=insurer.id):
        raise problem(409, "name_taken", "name")
    insurer.name, insurer.coverage, insurer.listed_only = data.name, data.coverage, data.listed_only
    insurer.tin, insurer.phone, insurer.is_active = _clean(data.tin), _clean(data.phone), data.is_active
    db.commit()
    return insurer_out(insurer)


# ---------- an insurer's terms per product ----------

class TermsIn(BaseModel):
    coverage: int | None = Field(default=None, ge=0, le=100)  # empty: the insurer's own percent; 0: not covered
    tariff: int | None = Field(default=None, ge=0, le=1_000_000_000)  # empty: the shop's price


def _terms_out(t: InsurerProduct, product: Product) -> dict:
    return {"product_id": str(product.id), "name": product.name, "sku": product.sku, "coverage": t.coverage,
            "tariff": t.tariff, "price": product.prices()["gross"],
            "tariff_gross": product.prices(t.tariff)["gross"] if t.tariff is not None else None}


@router.get("/insurers/{insurer_id}/products")
def list_terms(insurer_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    insurer = _insurer(db, person, insurer_id)
    rows = db.execute(select(InsurerProduct, Product).join(Product, Product.id == InsurerProduct.product_id)
                      .where(InsurerProduct.insurer_id == insurer.id).order_by(Product.name)).all()
    return [_terms_out(t, p) for t, p in rows]


@router.put("/insurers/{insurer_id}/products/{product_id}")
def set_terms(insurer_id: uuid.UUID, product_id: uuid.UUID, data: TermsIn, person: Person = Depends(manager),
              db: Session = Depends(tenant_db)):
    insurer = _insurer(db, person, insurer_id)
    product = _get_product(db, person, product_id)
    terms = db.scalar(select(InsurerProduct).where(InsurerProduct.insurer_id == insurer.id,
                                                   InsurerProduct.product_id == product.id))
    if terms is None:
        terms = InsurerProduct(org_id=person.org_id, insurer_id=insurer.id, product_id=product.id)
        db.add(terms)
    terms.coverage, terms.tariff = data.coverage, data.tariff
    db.commit()
    return _terms_out(terms, product)


@router.delete("/insurers/{insurer_id}/products/{product_id}", status_code=204)
def remove_terms(insurer_id: uuid.UUID, product_id: uuid.UUID, person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    insurer = _insurer(db, person, insurer_id)
    terms = db.scalar(select(InsurerProduct).where(InsurerProduct.insurer_id == insurer.id,
                                                   InsurerProduct.product_id == product_id))
    if terms is not None:
        db.delete(terms)
        db.commit()


# ---------- claims ----------

def _window(start: date, end: date) -> tuple[datetime, datetime]:
    if end < start:
        raise problem(422, "bad_range", "to")
    return datetime.combine(start, time(0), tzinfo=TIMEZONE), datetime.combine(end + timedelta(days=1), time(0), tzinfo=TIMEZONE)


def _unclaimed(person: Person, insurer_id: uuid.UUID, start: date, end: date):
    since, until = _window(start, end)
    claimed = select(ClaimSale.sale_id)
    return (select(Sale).where(Sale.org_id == person.org_id, Sale.insurer_id == insurer_id, Sale.insurer_share > 0,
                               Sale.created_at >= since, Sale.created_at < until, Sale.id.not_in(claimed))
            .order_by(Sale.seq))


def _sale_row(s: Sale) -> dict:
    return {"id": str(s.id), "number": s.number, "created_at": s.created_at.isoformat(), "branch": s.branch.name,
            "member_number": s.member_number, "member_name": s.member_name, "total": s.total,
            "insurer_share": s.insurer_share, "patient_share": s.total - s.insurer_share,
            "lines": [{"name": l.name, "quantity": format(l.quantity.normalize(), "f"), "total": l.total,
                       "coverage": l.coverage, "insurer_share": l.insurer_share,
                       "prescription_number": l.prescription_number, "prescriber": l.prescriber}
                      for l in s.lines if l.insurer_share]}


@router.get("/insurance/unclaimed")
def unclaimed(insurer_id: uuid.UUID, start: date | None = Query(None, alias="from"),
              end: date | None = Query(None, alias="to"), person: Person = Depends(manager),
              db: Session = Depends(tenant_db)):
    _insurer(db, person, insurer_id)
    end = end or today()
    start = start or end.replace(day=1)
    sales = db.scalars(_unclaimed(person, insurer_id, start, end)).all()
    return {"from": start, "to": end, "sales": [_sale_row(s) for s in sales],
            "total": sum(s.insurer_share for s in sales)}


def claim_out(c: InsuranceClaim, db: Session | None = None) -> dict:
    data = {"id": str(c.id), "number": c.number, "insurer_id": str(c.insurer_id), "insurer": c.insurer.name,
            "from": c.period_from.isoformat(), "to": c.period_to.isoformat(), "status": c.status, "total": c.total,
            "paid_amount": c.paid_amount, "paid_reference": c.paid_reference,
            "rejected": (c.total - c.paid_amount) if c.paid_amount is not None else None,
            "note": c.note, "user_name": c.user_name, "created_at": c.created_at.isoformat(),
            "sent_at": c.sent_at.isoformat() if c.sent_at else None, "paid_at": c.paid_at.isoformat() if c.paid_at else None}
    if db is not None:
        rows = db.scalars(select(ClaimSale).where(ClaimSale.claim_id == c.id)).all()
        data["sales"] = sorted((_sale_row(r.sale) for r in rows), key=lambda r: r["number"])
    return data


class ClaimIn(BaseModel):
    insurer_id: uuid.UUID
    start: date = Field(alias="from")
    end: date = Field(alias="to")
    note: str | None = Field(default=None, max_length=300)


@router.post("/insurance/claims", status_code=201)
def create_claim(data: ClaimIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Claims every insured sale of the period not claimed yet."""
    insurer = _insurer(db, person, data.insurer_id)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"claims:{person.org_id}"})
    sales = db.scalars(_unclaimed(person, insurer.id, data.start, data.end)).all()
    if not sales:
        raise problem(409, "nothing_to_claim")
    seq = (db.scalar(select(func.max(InsuranceClaim.seq)).where(InsuranceClaim.org_id == person.org_id)) or 0) + 1
    claim = InsuranceClaim(org_id=person.org_id, seq=seq, insurer_id=insurer.id, period_from=data.start,
                           period_to=data.end, status="draft", total=sum(s.insurer_share for s in sales),
                           note=_clean(data.note), user_name=person.name[:120] or person.email[:120])
    db.add(claim)
    db.flush()
    for s in sales:
        db.add(ClaimSale(org_id=person.org_id, claim_id=claim.id, sale_id=s.id, amount=s.insurer_share))
    db.commit()
    db.refresh(claim)
    return claim_out(claim, db)


def _claim(db: Session, person: Person, claim_id: uuid.UUID, lock: bool = False) -> InsuranceClaim:
    query = select(InsuranceClaim).where(InsuranceClaim.id == claim_id, InsuranceClaim.org_id == person.org_id)
    claim = db.scalar(query.with_for_update() if lock else query)
    if claim is None:
        raise problem(404, "not_found")
    return claim


@router.get("/insurance/claims")
def list_claims(insurer_id: uuid.UUID | None = None, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    query = select(InsuranceClaim).where(InsuranceClaim.org_id == person.org_id)
    if insurer_id is not None:
        query = query.where(InsuranceClaim.insurer_id == insurer_id)
    return [claim_out(c) for c in db.scalars(query.order_by(InsuranceClaim.seq.desc()).limit(300))]


@router.get("/insurance/claims/{claim_id}")
def get_claim(claim_id: uuid.UUID, format: str = "json", person: Person = Depends(manager),
              db: Session = Depends(tenant_db)):
    claim = claim_out(_claim(db, person, claim_id), db)
    if format != "csv":
        return claim
    out = io.StringIO()
    out.write("﻿")  # lets Excel read accents correctly
    writer = csv.writer(out)
    writer.writerow(["receipt", "date", "member_number", "member_name", "medicine", "quantity", "line_total",
                     "coverage_percent", "insurer_share", "prescription_number", "prescriber"])
    for s in claim["sales"]:
        for l in s["lines"]:
            writer.writerow([s["number"], s["created_at"][:10], s["member_number"], s["member_name"], l["name"],
                             l["quantity"], l["total"], l["coverage"], l["insurer_share"], l["prescription_number"],
                             l["prescriber"]])
    writer.writerow(["TOTAL", "", "", "", "", "", "", "", claim["total"], "", ""])
    from .reports import footer

    footer(writer, person, db)
    name = f"nezal-claim-{claim['number']}-{claim['insurer']}.csv".replace(" ", "-")
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/insurance/claims/{claim_id}/send")
def send_claim(claim_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    claim = _claim(db, person, claim_id, lock=True)
    if claim.status != "draft":
        raise problem(409, "already_sent")
    claim.status, claim.sent_at = "sent", utcnow()
    db.commit()
    return claim_out(claim, db)


class PaidIn(BaseModel):
    amount: int = Field(ge=0, le=10_000_000_000)
    reference: str | None = Field(default=None, max_length=60)


@router.post("/insurance/claims/{claim_id}/paid")
def claim_paid(claim_id: uuid.UUID, data: PaidIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    claim = _claim(db, person, claim_id, lock=True)
    if claim.status == "paid":
        raise problem(409, "already_paid")
    if data.amount > claim.total:
        raise problem(422, "more_than_claimed", "amount")
    claim.status, claim.paid_amount, claim.paid_reference, claim.paid_at = "paid", data.amount, _clean(data.reference), utcnow()
    claim.sent_at = claim.sent_at or claim.paid_at
    db.commit()
    return claim_out(claim, db)
