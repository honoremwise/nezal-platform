"""/api/suppliers and /api/purchases: suppliers, purchase orders, and receiving goods against them.

A purchase order is a draft until it is marked as ordered; only then can goods be received.
Receiving adds stock through the stock history (linked to the order) and can be done in parts.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import Product, ProductPack, PurchaseOrder, PurchaseOrderLine, StockOperation, Supplier, utcnow
from ..pricing import whole
from ..stock import StockProblem, check_quantity, show
from .api import _clean, problem, tenant_db
from .stock import _already_done, _branch, _finish, _operation, _product, _stock_problem, _start, receive_line

router = APIRouter(prefix="/api")

Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
Note = Annotated[str | None, Field(default=None, max_length=300)]


# ---------- suppliers ----------

class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=254)
    tin: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=200)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if not v:
            return None
        try:
            return validate_email(v, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            raise ValueError("not an email address")


def _supplier(s: Supplier) -> dict:
    return {"id": str(s.id), "name": s.name, "phone": s.phone, "email": s.email, "tin": s.tin,
            "address": s.address, "is_active": s.is_active}


def _get_supplier(db: Session, person: Person, supplier_id: uuid.UUID) -> Supplier:
    supplier = db.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.org_id == person.org_id))
    if supplier is None:
        raise problem(404, "not_found", "supplier_id")
    return supplier


def _supplier_name_taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(Supplier.id).where(Supplier.org_id == person.org_id, func.lower(Supplier.name) == name.lower())
    if exclude is not None:
        query = query.where(Supplier.id != exclude)
    return db.scalar(query) is not None


@router.get("/suppliers")
def list_suppliers(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Supplier).where(Supplier.org_id == person.org_id).order_by(Supplier.name)).all()
    return [_supplier(s) for s in rows]


@router.post("/suppliers", status_code=201)
def create_supplier(data: SupplierIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _supplier_name_taken(db, person, data.name):
        raise problem(409, "name_taken", "name")
    supplier = Supplier(org_id=person.org_id, name=data.name, phone=_clean(data.phone), email=data.email,
                        tin=_clean(data.tin), address=_clean(data.address), is_active=data.is_active)
    db.add(supplier)
    db.commit()
    return _supplier(supplier)


@router.patch("/suppliers/{supplier_id}")
def update_supplier(supplier_id: uuid.UUID, data: SupplierIn, person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    supplier = _get_supplier(db, person, supplier_id)
    if _supplier_name_taken(db, person, data.name, exclude=supplier.id):
        raise problem(409, "name_taken", "name")
    supplier.name, supplier.phone, supplier.email = data.name, _clean(data.phone), data.email
    supplier.tin, supplier.address, supplier.is_active = _clean(data.tin), _clean(data.address), data.is_active
    db.commit()
    return _supplier(supplier)


# ---------- purchase orders ----------

class OrderLineIn(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity  # in packs when pack_id is given
    unit_cost: int = Field(default=0, ge=0, le=1_000_000_000)  # per pack when pack_id is given
    pack_id: uuid.UUID | None = None


def _amount(line: PurchaseOrderLine) -> Decimal:
    if line.pack_size and line.pack_cost is not None:
        return (line.quantity / line.pack_size) * line.pack_cost
    return line.quantity * line.unit_cost


class OrderIn(BaseModel):
    supplier_id: uuid.UUID
    branch_id: uuid.UUID
    expected_on: date | None = None
    note: Note = None
    lines: list[OrderLineIn] = Field(min_length=1, max_length=200)


def _order(po: PurchaseOrder, full: bool = True) -> dict:
    total = sum((_amount(line) for line in po.lines), Decimal(0))
    ordered = sum((line.quantity for line in po.lines), Decimal(0))
    received = sum((line.received for line in po.lines), Decimal(0))
    data = {
        "id": str(po.id), "number": po.number, "status": po.status,
        "supplier_id": str(po.supplier_id), "supplier": po.supplier.name,
        "branch_id": str(po.branch_id), "branch": po.branch.name,
        "expected_on": po.expected_on, "note": po.note, "user_name": po.user_name,
        "created_at": po.created_at.isoformat(), "ordered_at": po.ordered_at.isoformat() if po.ordered_at else None,
        "total": whole(total), "lines_count": len(po.lines),
        "ordered_quantity": show(ordered), "received_quantity": show(received),
    }
    if full:
        data["lines"] = [{
            "id": str(line.id), "product_id": str(line.product_id), "product": line.product.name,
            "sku": line.product.sku, "unit": line.product.unit, "tracks_lots": line.product.tracks_lots,
            "quantity": show(line.quantity), "unit_cost": line.unit_cost,
            "received": show(line.received), "remaining": show(line.quantity - line.received),
            "amount": whole(_amount(line)),
            "pack_id": str(line.pack_id) if line.pack_id else None, "pack_name": line.pack_name,
            "pack_size": show(line.pack_size) if line.pack_size else None, "pack_cost": line.pack_cost,
            "packs": show(line.quantity / line.pack_size) if line.pack_size else None,
        } for line in po.lines]
    return data


def _get_order(db: Session, person: Person, order_id: uuid.UUID, lock: bool = False) -> PurchaseOrder:
    query = select(PurchaseOrder).where(PurchaseOrder.id == order_id, PurchaseOrder.org_id == person.org_id)
    if lock:
        query = query.with_for_update()
    order = db.scalar(query)
    if order is None:
        raise problem(404, "not_found")
    return order


def _fill(db: Session, person: Person, order: PurchaseOrder, data: OrderIn) -> None:
    supplier = _get_supplier(db, person, data.supplier_id)
    if not supplier.is_active:
        raise problem(409, "supplier_inactive", "supplier_id")
    _branch(db, person, data.branch_id, active=True)
    order.supplier_id, order.branch_id = supplier.id, data.branch_id
    order.expected_on, order.note = data.expected_on, _clean(data.note)
    lines = []
    for i, line in enumerate(data.lines):
        product = _product(db, person, line.product_id)
        pack = None
        if line.pack_id is not None:
            pack = db.scalar(select(ProductPack).where(ProductPack.id == line.pack_id, ProductPack.org_id == person.org_id,
                                                       ProductPack.product_id == product.id))
            if pack is None:
                raise problem(404, "not_found", f"lines.{i}.pack_id")
            if line.quantity != line.quantity.to_integral_value():
                raise problem(422, "whole_numbers_only", f"lines.{i}.quantity")
        quantity = line.quantity * (pack.size if pack else 1)
        try:
            check_quantity(product, quantity)
        except StockProblem as err:
            raise _stock_problem(err, f"lines.{i}.")
        # Kept in the product's own unit; the cost per unit is the pack's cost shared out.
        lines.append(PurchaseOrderLine(
            org_id=person.org_id, product_id=product.id, quantity=quantity,
            unit_cost=whole(Decimal(line.unit_cost) / pack.size) if pack else line.unit_cost,
            received=Decimal(0), position=i, pack_id=pack.id if pack else None,
            pack_name=pack.name if pack else None, pack_size=pack.size if pack else None,
            pack_cost=line.unit_cost if pack else None))
    order.lines.clear()
    db.flush()
    order.lines.extend(lines)


@router.get("/purchases")
def list_orders(status: str = "", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(PurchaseOrder).where(PurchaseOrder.org_id == person.org_id)
    if status == "open":
        query = query.where(PurchaseOrder.status.in_(("draft", "ordered", "partly_received")))
    elif status:
        query = query.where(PurchaseOrder.status == status)
    rows = db.scalars(query.order_by(PurchaseOrder.seq.desc()).limit(500)).all()
    return [_order(po, full=False) for po in rows]


@router.post("/purchases", status_code=201)
def create_order(data: OrderIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    # Numbers follow each other per business; the lock stops two new orders taking the same one.
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"po-number:{person.org_id}"})
    seq = (db.scalar(select(func.max(PurchaseOrder.seq)).where(PurchaseOrder.org_id == person.org_id)) or 0) + 1
    order = PurchaseOrder(org_id=person.org_id, seq=seq, status="draft", user_id=person.user_id,
                          user_name=person.name[:120] or person.email[:120], supplier_id=data.supplier_id,
                          branch_id=data.branch_id)
    _fill(db, person, order, data)
    db.add(order)
    db.commit()
    db.refresh(order)
    return _order(order)


@router.get("/purchases/{order_id}")
def get_order(order_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    order = _get_order(db, person, order_id)
    receipts = db.scalars(select(StockOperation).where(StockOperation.purchase_order_id == order.id)
                          .order_by(StockOperation.created_at)).all()
    return {**_order(order), "receipts": [_operation(op) for op in receipts]}


@router.put("/purchases/{order_id}")
def edit_order(order_id: uuid.UUID, data: OrderIn, person: Person = Depends(manager),
               db: Session = Depends(tenant_db)):
    order = _get_order(db, person, order_id, lock=True)
    if order.status != "draft":
        raise problem(409, "not_a_draft")
    _fill(db, person, order, data)
    db.commit()
    db.refresh(order)
    return _order(order)


@router.post("/purchases/{order_id}/order")
def mark_ordered(order_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    order = _get_order(db, person, order_id, lock=True)
    if order.status != "draft":
        raise problem(409, "not_a_draft")
    order.status, order.ordered_at = "ordered", utcnow()
    db.commit()
    return _order(order)


@router.post("/purchases/{order_id}/cancel")
def cancel_order(order_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    order = _get_order(db, person, order_id, lock=True)
    if order.status not in ("draft", "ordered"):
        raise problem(409, "cannot_cancel")
    order.status = "cancelled"
    db.commit()
    return _order(order)


class ReceiveLineIn(BaseModel):
    line_id: uuid.UUID
    quantity: Quantity
    lot_code: str | None = Field(default=None, max_length=60)
    expires_on: date | None = None


class ReceiveOrderIn(BaseModel):
    id: uuid.UUID  # made by the screen: sending twice receives once
    lines: list[ReceiveLineIn] = Field(min_length=1, max_length=200)
    note: Note = None


@router.post("/purchases/{order_id}/receive", status_code=201)
def receive_order(order_id: uuid.UUID, data: ReceiveOrderIn, response: Response, person: Person = Depends(manager),
                  db: Session = Depends(tenant_db)):
    if (done := _already_done(db, person, data.id, response)) is not None:
        return done
    order = _get_order(db, person, order_id, lock=True)  # one delivery at a time per order
    if order.status not in ("ordered", "partly_received"):
        raise problem(409, "not_ordered")
    _branch(db, person, order.branch_id, active=True)
    lines = {line.id: line for line in order.lines}
    op = _start(person, data.id, "receive", order.branch_id, note=_clean(data.note), purchase_order_id=order.id)
    for i, item in enumerate(data.lines):
        line = lines.get(item.line_id)
        if line is None:
            raise problem(404, "not_found", f"lines.{i}.line_id")
        if line.received + item.quantity > line.quantity:
            raise problem(409, "more_than_ordered", f"lines.{i}.quantity")
        receive_line(db, person, op, line.product, item.quantity, item.lot_code, item.expires_on, f"lines.{i}.")
        line.received += item.quantity
    order.status = "received" if all(l.received >= l.quantity for l in order.lines) else "partly_received"
    response.status_code = 201
    return {**_finish(db, op), "order": _order(order)}
