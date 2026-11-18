"""/api/shifts and /api/sales: the till.

A cashier opens a shift at a branch with a cash float, sells, and closes the shift by counting
the cash. Prices, discounts, VAT and change are always worked out here, never by the screen.
"""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import (
    Branch,
    Business,
    CreditNote,
    CustomerPayment,
    Product,
    ProductPack,
    ProductShelf,
    PurchaseOrder,
    PurchaseOrderLine,
    Sale,
    SaleDiscount,
    SaleLine,
    SalePayment,
    Shift,
    StockMovement,
    StockOperation,
    utcnow,
)
from ..pricing import TIMEZONE, Basket, Line, PricingProblem, price_basket, price_in_force
from ..stock import StockProblem, allocate, check_quantity, lock
from .api import _clean, problem, tenant_db
from .stock import _branch, _product, _stock_problem
from .customers import balance, get_customer, lock_customer, phone_digits
from .deliveries import delivery_out, start_delivery
from ..models import Delivery

router = APIRouter(prefix="/api")

Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
Money = Annotated[int, Field(ge=0, le=10_000_000_000)]


# ---------- shifts ----------

def _shift_summary(db: Session, shift: Shift) -> dict:
    sales = db.execute(
        select(func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0), func.coalesce(func.sum(Sale.change), 0))
        .where(Sale.shift_id == shift.id)
    ).one()
    by_method = dict(db.execute(
        select(SalePayment.method, func.sum(SalePayment.amount)).join(Sale, Sale.id == SalePayment.sale_id)
        .where(Sale.shift_id == shift.id).group_by(SalePayment.method)
    ).all())
    refunds = int(db.scalar(select(func.coalesce(func.sum(CreditNote.total), 0)).where(
        CreditNote.shift_id == shift.id, CreditNote.status == "approved", CreditNote.refund_method == "cash")))
    collected = int(db.scalar(select(func.coalesce(func.sum(CustomerPayment.amount), 0))
                              .where(CustomerPayment.shift_id == shift.id)))
    cash_in = int(by_method.get("cash", 0)) - int(sales[2]) - refunds + collected
    expected = shift.opening_float + cash_in
    return {
        "id": str(shift.id), "branch_id": str(shift.branch_id), "branch": shift.branch.name,
        "user_name": shift.user_name, "opening_float": shift.opening_float,
        "opened_at": shift.opened_at.isoformat(), "closed_at": shift.closed_at.isoformat() if shift.closed_at else None,
        "sales": int(sales[0]), "total": int(sales[1]),
        "payments": {m: int(v) for m, v in by_method.items()}, "cash_refunds": refunds, "debt_cash": collected,
        "expected_cash": shift.expected_cash if shift.closed_at else expected,
        "counted_cash": shift.counted_cash,
        "difference": (shift.counted_cash - shift.expected_cash) if shift.closed_at else None,
        "note": shift.note,
    }


def _open_shift(db: Session, person: Person, branch_id: uuid.UUID) -> Shift | None:
    return db.scalar(select(Shift).where(Shift.org_id == person.org_id, Shift.branch_id == branch_id,
                                         Shift.user_id == person.user_id, Shift.closed_at.is_(None)))


@router.get("/shifts/current")
def current_shift(branch_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _branch(db, person, branch_id)
    shift = _open_shift(db, person, branch_id)
    return _shift_summary(db, shift) if shift else None


class OpenShiftIn(BaseModel):
    branch_id: uuid.UUID
    opening_float: Money = 0


@router.post("/shifts/open", status_code=201)
def open_shift(data: OpenShiftIn, response: Response, person: Person = Depends(current_person),
               db: Session = Depends(tenant_db)):
    _branch(db, person, data.branch_id, active=True)
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
               {"k": f"shift:{data.branch_id}:{person.user_id}"})
    shift = _open_shift(db, person, data.branch_id)
    if shift is not None:
        response.status_code = 200
        return _shift_summary(db, shift)
    shift = Shift(org_id=person.org_id, branch_id=data.branch_id, user_id=person.user_id,
                  user_name=person.name[:120] or person.email[:120], opening_float=data.opening_float)
    db.add(shift)
    db.commit()
    db.refresh(shift)
    return _shift_summary(db, shift)


class CloseShiftIn(BaseModel):
    counted_cash: Money
    note: str | None = Field(default=None, max_length=300)


@router.post("/shifts/{shift_id}/close")
def close_shift(shift_id: uuid.UUID, data: CloseShiftIn, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    shift = db.scalar(select(Shift).where(Shift.id == shift_id, Shift.org_id == person.org_id).with_for_update())
    if shift is None or (shift.user_id != person.user_id and not person.can_manage):
        raise problem(404, "not_found")
    if shift.closed_at is not None:
        raise problem(409, "shift_closed")
    summary = _shift_summary(db, shift)
    shift.expected_cash, shift.counted_cash = summary["expected_cash"], data.counted_cash
    shift.closed_at, shift.note = utcnow(), _clean(data.note)
    db.commit()
    return _shift_summary(db, shift)


# ---------- the basket ----------

class SaleLineIn(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity  # in packs when pack_id is given
    pack_id: uuid.UUID | None = None
    lot_id: uuid.UUID | None = None
    prescription_number: str | None = Field(default=None, max_length=60)
    prescriber: str | None = Field(default=None, max_length=120)


class BasketIn(BaseModel):
    branch_id: uuid.UUID
    lines: list[SaleLineIn] = Field(min_length=1, max_length=200)
    coupon_code: str | None = Field(default=None, max_length=30)
    customer_id: uuid.UUID | None = None
    customer_name: str | None = Field(default=None, max_length=120)
    customer_phone: str | None = Field(default=None, max_length=32)
    delivery_fee: Money = 0
    delivery_address: str | None = Field(default=None, max_length=200)


class PaymentIn(BaseModel):
    method: Literal["cash", "momo", "card", "account"]  # account: the customer pays later
    amount: Annotated[int, Field(gt=0, le=10_000_000_000)]
    reference: str | None = Field(default=None, max_length=60)


class SaleIn(BasketIn):
    id: uuid.UUID  # made by the till: a sale sent twice is recorded once
    payments: list[PaymentIn] = Field(min_length=1, max_length=5)
    note: str | None = Field(default=None, max_length=300)


_phone = phone_digits


def _vat_registered(db: Session, person: Person) -> bool:
    business = db.get(Business, person.org_id)
    return True if business is None else business.vat_registered


def _pack(db: Session, person: Person, product: Product, pack_id: uuid.UUID | None, field: str) -> ProductPack | None:
    if pack_id is None:
        return None
    pack = db.scalar(select(ProductPack).where(ProductPack.id == pack_id, ProductPack.org_id == person.org_id,
                                               ProductPack.product_id == product.id))
    if pack is None:
        raise problem(404, "not_found", field)
    if not pack.is_active:
        raise problem(409, "pack_inactive", field)
    return pack


def _build(db: Session, person: Person, data: BasketIn, for_sale: bool) -> tuple[Basket, list[SaleLineIn]]:
    _branch(db, person, data.branch_id, active=True)
    phone = _phone(data.customer_phone)
    if data.customer_id is not None:
        customer = get_customer(db, person, data.customer_id)
        if not customer.is_active:
            raise problem(409, "customer_inactive", "customer_id")
        phone = phone or customer.phone
    taxed = _vat_registered(db, person)
    lines = []
    for i, item in enumerate(data.lines):
        product = _product(db, person, item.product_id)
        if not product.is_active:
            raise problem(409, "product_inactive", f"lines.{i}.product_id")
        pack = _pack(db, person, product, item.pack_id, f"lines.{i}.pack_id")
        if pack is not None and item.quantity != item.quantity.to_integral_value():
            raise problem(422, "whole_numbers_only", f"lines.{i}.quantity")  # packs are counted
        try:
            check_quantity(product, item.quantity * (pack.size if pack else 1))
        except StockProblem as err:
            raise _stock_problem(err, f"lines.{i}.")
        if for_sale and product.needs_prescription and not (item.prescription_number or "").strip():
            raise problem(422, "prescription_required", f"lines.{i}.prescription_number")
        lines.append(Line(product=product, quantity=item.quantity, taxed=taxed, pack=pack,
                          price=price_in_force(db, product, data.branch_id)))
    try:
        basket = price_basket(db, person.org_id, lines, data.coupon_code, phone, data.delivery_fee)
    except PricingProblem as err:
        raise problem(422, err.code, err.field)
    return basket, data.lines


def _shelves(db: Session, branch_id: uuid.UUID, product_ids: list) -> dict:
    if not product_ids:
        return {}
    rows = db.execute(select(ProductShelf.product_id, ProductShelf.shelf)
                      .where(ProductShelf.branch_id == branch_id, ProductShelf.product_id.in_(product_ids))).all()
    return dict(rows)


def _basket_out(basket: Basket, shelves: dict) -> dict:
    return {
        "lines": [{
            "product_id": str(l.product.id), "name": l.product.name, "sku": l.product.sku, "unit": l.product.unit,
            "quantity": format(l.quantity.normalize(), "f"), "unit_price": l.unit_price, "gross": l.gross,
            "pack_id": str(l.pack.id) if l.pack else None, "pack_name": l.pack.name if l.pack else None,
            "base_quantity": format(l.base_quantity.normalize(), "f"),
            "discount": l.discount, "total": l.total, "vat": l.vat, "vat_class": l.product.vat_class,
            "needs_prescription": l.product.needs_prescription, "tracks_lots": l.product.tracks_lots,
            "shelf": shelves.get(l.product.id),
        } for l in basket.lines],
        "discounts": [{"name": a.coupon.name, "code": a.coupon.code, "amount": a.amount} for a in basket.applied],
        "subtotal": basket.subtotal, "discount": basket.discount, "delivery_fee": basket.delivery_fee,
        "vat": basket.vat, "total": basket.total,
    }


@router.post("/sales/quote")
def quote(data: BasketIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """What this basket costs right now (the till shows it as the cashier scans)."""
    basket, _ = _build(db, person, data, for_sale=False)
    return _basket_out(basket, _shelves(db, data.branch_id, [l.product.id for l in basket.lines]))


# ---------- selling ----------

def _last_cost(db: Session, person: Person, product_id: uuid.UUID) -> int | None:
    return db.scalar(
        select(PurchaseOrderLine.unit_cost).join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
        .where(PurchaseOrderLine.org_id == person.org_id, PurchaseOrderLine.product_id == product_id,
               PurchaseOrder.status.in_(("partly_received", "received")))
        .order_by(PurchaseOrder.updated_at.desc()).limit(1)
    )


def _sale(sale: Sale, db: Session | None = None) -> dict:
    delivery = db.scalar(select(Delivery).where(Delivery.sale_id == sale.id)) if db is not None else None
    return {
        "delivery": delivery_out(delivery, full=False) if delivery else None,
        "id": str(sale.id), "number": sale.number, "branch_id": str(sale.branch_id), "branch": sale.branch.name,
        "user_name": sale.user_name, "created_at": sale.created_at.isoformat(),
        "customer_id": str(sale.customer_id) if sale.customer_id else None, "customer_name": sale.customer_name, "customer_phone": sale.customer_phone,
        "delivery_fee": sale.delivery_fee, "delivery_address": sale.delivery_address,
        "subtotal": sale.subtotal, "discount": sale.discount, "vat": sale.vat, "total": sale.total,
        "paid": sale.paid, "change": sale.change, "note": sale.note,
        "lines": [{
            "product_id": str(l.product_id), "name": l.name, "sku": l.sku, "unit": l.unit,
            "quantity": format(l.quantity.normalize(), "f"), "unit_price": l.unit_price, "gross": l.gross,
            "pack_name": l.pack_name,
            "packs": format((l.quantity / l.pack_size).normalize(), "f") if l.pack_size else None,
            "discount": l.discount, "total": l.total, "vat": l.vat, "vat_class": l.vat_class, "vat_rate": l.vat_rate,
            "prescription_number": l.prescription_number, "prescriber": l.prescriber,
        } for l in sale.lines],
        "payments": [{"method": p.method, "amount": p.amount, "reference": p.reference} for p in sale.payments],
        "discounts": [{"name": d.name, "code": d.code, "amount": d.amount} for d in sale.discounts],
    }


@router.post("/sales", status_code=201)
def make_sale(data: SaleIn, response: Response, person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    existing = db.scalar(select(Sale).where(Sale.id == data.id, Sale.org_id == person.org_id))
    if existing is not None:
        response.status_code = 200
        return _sale(existing, db)
    shift = _open_shift(db, person, data.branch_id)
    if shift is None:
        raise problem(409, "no_open_shift")

    # Hold the stock of every product in the basket (fixed order: no two tills wait on each other).
    for product_id in sorted({line.product_id for line in data.lines}, key=str):
        lock(db, data.branch_id, product_id)
    basket, items = _build(db, person, data, for_sale=True)

    if data.delivery_fee and not (data.delivery_address or "").strip():
        raise problem(422, "address_required", "delivery_address")

    paid = sum(p.amount for p in data.payments)
    if paid < basket.total:
        raise problem(422, "not_enough_paid", "payments")
    change = paid - basket.total
    if change > sum(p.amount for p in data.payments if p.method == "cash"):
        raise problem(422, "change_only_from_cash", "payments")

    customer = get_customer(db, person, data.customer_id) if data.customer_id is not None else None
    on_account = sum(p.amount for p in data.payments if p.method == "account")
    if on_account:
        if customer is None:
            raise problem(422, "customer_required", "customer_id")
        lock_customer(db, customer.id)
        if on_account > customer.credit_limit - balance(db, customer.id, person.org_id):
            raise problem(409, "over_credit_limit", "payments")

    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"sale-number:{person.org_id}"})
    seq = (db.scalar(select(func.max(Sale.seq)).where(Sale.org_id == person.org_id)) or 0) + 1
    sale = Sale(
        id=data.id, org_id=person.org_id, seq=seq, branch_id=data.branch_id, shift_id=shift.id,
        user_id=person.user_id, user_name=person.name[:120] or person.email[:120],
        customer_id=customer.id if customer else None,
        customer_name=_clean(data.customer_name) or (customer.name if customer else None),
        customer_phone=_phone(data.customer_phone) or (customer.phone if customer else None),
        delivery_fee=data.delivery_fee, delivery_address=_clean(data.delivery_address),
        subtotal=basket.subtotal, discount=basket.discount, vat=basket.vat, total=basket.total,
        paid=paid, change=change, note=_clean(data.note),
    )
    for i, (line, item) in enumerate(zip(basket.lines, items)):
        sale.lines.append(SaleLine(
            org_id=person.org_id, position=i, product_id=line.product.id, name=line.product.name,
            sku=line.product.sku, unit=line.product.unit, quantity=line.base_quantity, unit_price=line.unit_price,
            pack_id=line.pack.id if line.pack else None, pack_name=line.pack.name if line.pack else None,
            pack_size=line.pack.size if line.pack else None,
            vat_class=line.product.vat_class, vat_rate=line.vat_rate, gross=line.gross, discount=line.discount,
            total=line.total, vat=line.vat, unit_cost=_last_cost(db, person, line.product.id),
            prescription_number=_clean(item.prescription_number), prescriber=_clean(item.prescriber),
        ))
    for p in data.payments:
        sale.payments.append(SalePayment(org_id=person.org_id, method=p.method, amount=p.amount,
                                         reference=_clean(p.reference)))
    for a in basket.applied:
        sale.discounts.append(SaleDiscount(org_id=person.org_id, coupon_id=a.coupon.id, name=a.coupon.name,
                                           code=a.coupon.code, amount=a.amount))
    db.add(sale)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise problem(409, "duplicate_operation")

    # The goods leave the branch's stock, earliest expiry first.
    op = StockOperation(id=uuid.uuid4(), org_id=person.org_id, kind="sale", branch_id=data.branch_id,
                        sale_id=sale.id, user_id=person.user_id, user_name=sale.user_name)
    db.add(op)
    for i, (line, item) in enumerate(zip(basket.lines, items)):
        try:
            takes = allocate(db, line.product, data.branch_id, line.base_quantity, item.lot_id)
        except StockProblem as err:
            raise _stock_problem(err, f"lines.{i}.")
        for take in takes:
            op.movements.append(StockMovement(org_id=person.org_id, branch_id=data.branch_id, product_id=line.product.id,
                                              lot_id=take.lot_id, quantity=-take.quantity, position=len(op.movements)))
        db.flush()
    if (data.delivery_address or "").strip():
        start_delivery(db, person, sale)
    db.commit()
    db.refresh(sale)
    return _sale(sale, db)


@router.get("/sales")
def list_sales(
    branch_id: uuid.UUID | None = None, day: date | None = None, customer_id: uuid.UUID | None = None,
    limit: int = Query(200, ge=1, le=1000), person: Person = Depends(current_person), db: Session = Depends(tenant_db),
):
    query = select(Sale).where(Sale.org_id == person.org_id)
    if customer_id is not None:
        query = query.where(Sale.customer_id == customer_id)
    if branch_id is not None:
        query = query.where(Sale.branch_id == branch_id)
    if day is not None:
        start = datetime.combine(day, time(0), tzinfo=TIMEZONE)
        query = query.where(Sale.created_at >= start, Sale.created_at < start + timedelta(days=1))
    rows = db.scalars(query.order_by(Sale.seq.desc()).limit(limit)).all()
    return [{
        "id": str(s.id), "number": s.number, "branch": s.branch.name, "user_name": s.user_name,
        "created_at": s.created_at.isoformat(), "customer_name": s.customer_name, "total": s.total,
        "discount": s.discount, "delivery_fee": s.delivery_fee,
        "methods": sorted({p.method for p in s.payments}),
    } for s in rows]


@router.get("/sales/{sale_id}")
def get_sale(sale_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    sale = db.scalar(select(Sale).where(Sale.id == sale_id, Sale.org_id == person.org_id))
    if sale is None:
        raise problem(404, "not_found")
    from .business import business_out
    from .returns import credit_note_out

    notes = db.scalars(select(CreditNote).where(CreditNote.sale_id == sale.id).order_by(CreditNote.seq)).all()
    return {**_sale(sale, db), "business": business_out(db.get(Business, person.org_id)),
            "returns": [credit_note_out(cn) for cn in notes]}
