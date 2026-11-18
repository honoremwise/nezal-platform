"""/api/coupons: discount codes and automatic promotions (owners and administrators)."""

import re
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import Category, Coupon, CouponTarget, Product, SaleDiscount
from .api import problem, tenant_db

router = APIRouter(prefix="/api/coupons")
CODE = re.compile(r"^[A-Z0-9-]{3,30}$")


class CouponIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    code: str | None = Field(default=None, max_length=30)
    automatic: bool = False  # applies by itself, no code needed (e.g. buy 2 get 1)
    kind: Literal["percent", "amount", "buy_get"]
    percent: int | None = Field(default=None, ge=1, le=100)
    amount: int | None = Field(default=None, ge=1, le=1_000_000_000)
    buy_qty: int | None = Field(default=None, ge=1, le=1000)
    get_qty: int | None = Field(default=None, ge=1, le=1000)
    applies_to: Literal["all", "categories", "products"] = "all"
    category_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    product_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    min_spend: int = Field(default=0, ge=0, le=1_000_000_000)
    starts_on: date | None = None
    ends_on: date | None = None
    max_uses: int | None = Field(default=None, ge=1)
    once_per_customer: bool = False
    is_active: bool = True

    @model_validator(mode="after")
    def _consistent(self):
        self.name = self.name.strip()
        self.code = (self.code or "").strip().upper() or None
        if not self.automatic and (self.code is None or not CODE.match(self.code)):
            raise ValueError("code: 3 to 30 letters, digits or hyphens")
        if self.kind == "percent" and self.percent is None:
            raise ValueError("percent required")
        if self.kind == "amount" and self.amount is None:
            raise ValueError("amount required")
        if self.kind == "buy_get" and (self.buy_qty is None or self.get_qty is None):
            raise ValueError("buy and get quantities required")
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("ends before it starts")
        if self.applies_to == "categories" and not self.category_ids:
            raise ValueError("choose at least one category")
        if self.applies_to == "products" and not self.product_ids:
            raise ValueError("choose at least one product")
        return self


def _coupon(db: Session, c: Coupon) -> dict:
    uses = db.scalar(select(func.count()).select_from(SaleDiscount).where(SaleDiscount.coupon_id == c.id))
    given = db.scalar(select(func.coalesce(func.sum(SaleDiscount.amount), 0)).where(SaleDiscount.coupon_id == c.id))
    return {
        "id": str(c.id), "name": c.name, "code": c.code, "automatic": c.automatic, "kind": c.kind,
        "percent": c.percent, "amount": c.amount, "buy_qty": c.buy_qty, "get_qty": c.get_qty,
        "applies_to": c.applies_to,
        "category_ids": [str(t.category_id) for t in c.targets if t.category_id],
        "product_ids": [str(t.product_id) for t in c.targets if t.product_id],
        "min_spend": c.min_spend, "starts_on": c.starts_on, "ends_on": c.ends_on, "max_uses": c.max_uses,
        "once_per_customer": c.once_per_customer, "is_active": c.is_active, "uses": uses, "given": int(given),
    }


def _fill(db: Session, person: Person, coupon: Coupon, data: CouponIn) -> None:
    if data.code:
        taken = db.scalar(select(Coupon.id).where(Coupon.org_id == person.org_id, Coupon.code == data.code,
                                                  Coupon.id != coupon.id))
        if taken:
            raise problem(409, "code_taken", "code")
    targets = []
    if data.applies_to == "categories":
        for cid in data.category_ids:
            if not db.scalar(select(Category.id).where(Category.id == cid, Category.org_id == person.org_id)):
                raise problem(404, "not_found", "category_ids")
            targets.append(CouponTarget(org_id=person.org_id, category_id=cid))
    elif data.applies_to == "products":
        for pid in data.product_ids:
            if not db.scalar(select(Product.id).where(Product.id == pid, Product.org_id == person.org_id)):
                raise problem(404, "not_found", "product_ids")
            targets.append(CouponTarget(org_id=person.org_id, product_id=pid))
    for key in ("name", "code", "automatic", "kind", "applies_to", "min_spend", "starts_on", "ends_on", "max_uses",
                "once_per_customer", "is_active"):
        setattr(coupon, key, getattr(data, key))
    coupon.percent = data.percent if data.kind == "percent" else None
    coupon.amount = data.amount if data.kind == "amount" else None
    coupon.buy_qty = data.buy_qty if data.kind == "buy_get" else None
    coupon.get_qty = data.get_qty if data.kind == "buy_get" else None
    coupon.targets.clear()
    db.flush()
    coupon.targets.extend(targets)


@router.get("")
def list_coupons(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Coupon).where(Coupon.org_id == person.org_id).order_by(Coupon.created_at.desc())).all()
    return [_coupon(db, c) for c in rows]


@router.post("", status_code=201)
def create_coupon(data: CouponIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    coupon = Coupon(id=uuid.uuid4(), org_id=person.org_id)
    db.add(coupon)
    _fill(db, person, coupon, data)
    db.commit()
    return _coupon(db, coupon)


@router.patch("/{coupon_id}")
def update_coupon(coupon_id: uuid.UUID, data: CouponIn, person: Person = Depends(manager),
                  db: Session = Depends(tenant_db)):
    coupon = db.scalar(select(Coupon).where(Coupon.id == coupon_id, Coupon.org_id == person.org_id))
    if coupon is None:
        raise problem(404, "not_found")
    _fill(db, person, coupon, data)
    db.commit()
    return _coupon(db, coupon)
