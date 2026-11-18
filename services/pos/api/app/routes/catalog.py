"""/api/products/{id}/packs and /prices: selling and buying by the pack, and prices from a date.

Packs: "Box of 10" = 10 of the product's unit, with its own barcode and (optionally) its own
price. Stock is always kept in the product's own unit.

Prices: a new price can start on a date, for one branch or for all of them. Prices that have
started are kept (receipts already show them); only ones that have not started can be removed.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import WHOLE_UNITS, Branch, Business, Product, ProductPack, ProductPrice
from ..pricing import whole
from ..pricing import price_in_force, today, unit_gross
from ..stock import show
from .api import _clean, _get_branch, _get_product, problem, tenant_db

router = APIRouter(prefix="/api")


# ---------- packs ----------

class PackIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    size: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
    barcode: str | None = Field(default=None, max_length=64)
    price: int | None = Field(default=None, ge=0, le=1_000_000_000)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def pack_out(product: Product, pack: ProductPack, price: int | None = None) -> dict:
    return {"id": str(pack.id), "product_id": str(pack.product_id), "name": pack.name, "size": show(pack.size),
            "barcode": pack.barcode, "price": pack.price, "is_active": pack.is_active,
            "gross": unit_gross(product, price, pack)}


def _get_pack(db: Session, person: Person, product: Product, pack_id: uuid.UUID) -> ProductPack:
    pack = db.scalar(select(ProductPack).where(ProductPack.id == pack_id, ProductPack.org_id == person.org_id,
                                               ProductPack.product_id == product.id))
    if pack is None:
        raise problem(404, "not_found")
    return pack


def _check_pack(db: Session, person: Person, product: Product, data: PackIn, exclude: uuid.UUID | None = None):
    if product.unit in WHOLE_UNITS and data.size != data.size.to_integral_value():
        raise problem(422, "whole_numbers_only", "size")
    if data.size == 1:
        raise problem(422, "pack_size_one", "size")
    barcode = _clean(data.barcode)
    if barcode:
        taken = db.scalar(select(Product.id).where(Product.org_id == person.org_id, Product.barcode == barcode))
        query = select(ProductPack.id).where(ProductPack.org_id == person.org_id, ProductPack.barcode == barcode)
        if exclude is not None:
            query = query.where(ProductPack.id != exclude)
        if taken is not None or db.scalar(query) is not None:
            raise problem(409, "barcode_taken", "barcode")


def _commit(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "barcode_taken", "barcode")


@router.get("/products/{product_id}/packs")
def list_packs(product_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    rows = db.scalars(select(ProductPack).where(ProductPack.product_id == product.id).order_by(ProductPack.size))
    return [pack_out(product, p) for p in rows]


@router.post("/products/{product_id}/packs", status_code=201)
def create_pack(product_id: uuid.UUID, data: PackIn, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    _check_pack(db, person, product, data)
    pack = ProductPack(org_id=person.org_id, product_id=product.id, name=data.name, size=data.size,
                       barcode=_clean(data.barcode), price=data.price, is_active=data.is_active)
    db.add(pack)
    _commit(db)
    return pack_out(product, pack)


@router.patch("/products/{product_id}/packs/{pack_id}")
def update_pack(product_id: uuid.UUID, pack_id: uuid.UUID, data: PackIn, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    pack = _get_pack(db, person, product, pack_id)
    _check_pack(db, person, product, data, exclude=pack.id)
    pack.name, pack.size, pack.barcode = data.name, data.size, _clean(data.barcode)
    pack.price, pack.is_active = data.price, data.is_active
    _commit(db)
    return pack_out(product, pack)


@router.get("/scan")
def scan(code: str = Query(min_length=1, max_length=64), branch_id: uuid.UUID | None = None,
         person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A scanned barcode: the product, and the pack if it is a pack's barcode."""
    from .api import _product

    code = code.strip()
    product = db.scalar(select(Product).where(Product.org_id == person.org_id, Product.barcode == code))
    pack = None
    if product is None:
        weighed = _scale_item(db, person, code, branch_id)
        if weighed is not None:
            return weighed
        pack = db.scalar(select(ProductPack).where(ProductPack.org_id == person.org_id, ProductPack.barcode == code))
        if pack is None:
            raise problem(404, "not_found", "code")
        product = db.get(Product, pack.product_id)
    price = price_in_force(db, product, branch_id) if branch_id else None
    return {"product": _product(product), "pack": pack_out(product, pack, price) if pack else None,
            "gross": unit_gross(product, price)}


# ---------- prices from a date ----------

class PriceIn(BaseModel):
    branch_id: uuid.UUID | None = None  # empty: every branch
    price: int = Field(ge=0, le=1_000_000_000)
    starts_on: date


def price_out(product: Product, row: ProductPrice, on: date) -> dict:
    return {"id": str(row.id), "branch_id": str(row.branch_id) if row.branch_id else None,
            "branch": row.branch.name if row.branch else None, "price": row.price,
            "gross": product.prices(row.price)["gross"], "starts_on": row.starts_on.isoformat(),
            "started": row.starts_on <= on, "user_name": row.user_name}


@router.get("/products/{product_id}/prices")
def list_prices(product_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Scheduled and past prices, and the price in force today at each branch."""
    product = _get_product(db, person, product_id)
    on = today()
    rows = db.scalars(select(ProductPrice).where(ProductPrice.product_id == product.id)
                      .order_by(ProductPrice.starts_on.desc(), ProductPrice.created_at.desc())).all()
    branches = db.scalars(select(Branch).where(Branch.org_id == person.org_id).order_by(Branch.name)).all()
    now = []
    for b in branches:
        price = price_in_force(db, product, b.id, on)
        now.append({"branch_id": str(b.id), "branch": b.name, "price": price, "gross": product.prices(price)["gross"]})
    return {"today": on.isoformat(), "now": now, "prices": [price_out(product, r, on) for r in rows]}


@router.post("/products/{product_id}/prices", status_code=201)
def add_price(product_id: uuid.UUID, data: PriceIn, person: Person = Depends(manager),
              db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    on = today()
    if data.starts_on < on:
        raise problem(422, "date_in_past", "starts_on")
    if data.branch_id is not None:
        _get_branch(db, person, data.branch_id)
    # One price per branch and date: a new one for the same date replaces it.
    same = db.scalars(select(ProductPrice).where(
        ProductPrice.product_id == product.id, ProductPrice.starts_on == data.starts_on,
        ProductPrice.branch_id.is_(None) if data.branch_id is None else ProductPrice.branch_id == data.branch_id))
    for row in same:
        db.delete(row)
    row = ProductPrice(org_id=person.org_id, product_id=product.id, branch_id=data.branch_id, price=data.price,
                       starts_on=data.starts_on, user_name=person.name[:120] or person.email[:120])
    db.add(row)
    db.commit()
    db.refresh(row)
    return price_out(product, row, on)


@router.delete("/products/{product_id}/prices/{price_id}", status_code=204)
def remove_price(product_id: uuid.UUID, price_id: uuid.UUID, person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    row = db.scalar(select(ProductPrice).where(ProductPrice.id == price_id, ProductPrice.product_id == product.id))
    if row is None:
        raise problem(404, "not_found")
    if row.starts_on <= today():
        raise problem(409, "price_started")
    db.delete(row)
    db.commit()


# ---------- supermarkets: scale barcodes and shelf labels ----------

def ean13_ok(code: str) -> bool:
    if len(code) != 13 or not code.isdigit():
        return False
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(code[:12]))
    return (10 - total % 10) % 10 == int(code[12])


def _scale_item(db: Session, person: Person, code: str, branch_id: uuid.UUID | None) -> dict | None:
    """A label printed by the scale: 2-digit flag, 5-digit PLU, 5-digit weight (grams) or price, check digit."""
    from .api import _product

    business = db.get(Business, person.org_id)
    if business is None or not business.scale_enabled or not ean13_ok(code) or not code.startswith(business.scale_prefix):
        return None
    product = db.scalar(select(Product).where(Product.org_id == person.org_id, Product.plu == code[2:7]))
    if product is None:
        return None
    value = int(code[7:12])
    price = price_in_force(db, product, branch_id) if branch_id else None
    unit_price = unit_gross(product, price)
    if business.scale_mode == "price":
        if unit_price <= 0:
            return None
        quantity = (Decimal(value) / unit_price).quantize(Decimal("0.001"))
    elif product.unit == "kg":
        quantity = Decimal(value) / 1000
    elif product.unit == "g":
        quantity = Decimal(value)
    else:
        return None  # a weight for something not sold by weight
    if quantity <= 0:
        return None
    return {"product": _product(product), "pack": None, "gross": unit_price, "quantity": show(quantity),
            "weighed": True, "label_price": value if business.scale_mode == "price" else whole(quantity * unit_price)}


@router.get("/labels")
def labels(branch_id: uuid.UUID, product_ids: str = "", category_id: uuid.UUID | None = None,
           person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Shelf labels: name, price in force at the branch, price per kg or litre, barcode."""
    _get_branch(db, person, branch_id)
    query = select(Product).where(Product.org_id == person.org_id, Product.is_active.is_(True))
    ids = [uuid.UUID(x) for x in product_ids.split(",") if x.strip()][:500] if product_ids else []
    if ids:
        query = query.where(Product.id.in_(ids))
    elif category_id is not None:
        query = query.where(Product.category_id == category_id)
    else:
        raise problem(422, "choose_products")
    out = []
    for p in db.scalars(query.order_by(Product.name).limit(500)):
        price = price_in_force(db, p, branch_id)
        gross = unit_gross(p, price)
        per = None
        if p.unit in ("g", "ml"):
            per = {"unit": "kg" if p.unit == "g" else "l", "price": gross * 1000}
        out.append({"product_id": str(p.id), "name": p.name, "sku": p.sku, "barcode": p.barcode, "plu": p.plu,
                    "unit": p.unit, "gross": gross, "per": per, "vat_class": p.vat_class,
                    "packs": [{"name": k.name, "gross": unit_gross(p, price, k), "barcode": k.barcode}
                              for k in p.packs if k.is_active]})
    return out
