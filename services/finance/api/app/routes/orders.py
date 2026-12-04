"""Quotes, sales orders and purchase orders; goods received; stock and its value.

A quote is sent, then accepted (made into a sales order or straight into an invoice) or declined. A sales order is
invoiced in one or more invoices. A purchase order is approved, its goods received (one or more times: stock up at the
order's price), then billed. Nothing reaches the books until goods are received or an invoice or bill is approved.
"""

import uuid
from datetime import date
from datetime import date as Day  # for fields named "date" that may be empty
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import stock
from ..auth import Person, current_person
from ..models import Business, Contact, Item, Order, OrderLine, StockMove, TaxRate
from ..service import account_of, audit, balances, clean, contact_of, line_amount, natural, post, problem, tax_on, today
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")
OrderKind = Literal["quote", "sales_order", "purchase_order"]
SEQ = {"quote": "quote_seq", "sales_order": "sales_order_seq", "purchase_order": "purchase_order_seq"}
TITLE = {"quote": "QUOTE", "sales_order": "SALES ORDER", "purchase_order": "PURCHASE ORDER"}
NAME = {"quote": "Quote", "sales_order": "Sales order", "purchase_order": "Purchase order"}


def _q(x) -> float:
    return float(Decimal(x))


def order_row(o: Order) -> dict:
    return {"id": str(o.id), "kind": o.kind, "number": o.number, "date": o.date.isoformat(),
            "due_date": o.due_date.isoformat() if o.due_date else None, "status": o.status, "contact_id": str(o.contact_id),
            "contact": o.contact.name, "reference": o.reference, "subtotal": o.subtotal, "tax": o.tax, "total": o.total,
            "currency": o.currency, "rate": float(o.rate or 1), "location_id": str(o.location_id) if o.location_id else None}


def order_out(db: Session, o: Order) -> dict:
    from ..models import Bill, BillLine, Invoice, InvoiceLine

    ids = [x.id for x in o.lines]
    made = []
    if ids:
        for model, line in ((Invoice, InvoiceLine), (Bill, BillLine)):
            parent = getattr(line, "invoice_id" if model is Invoice else "bill_id")
            for d in db.scalars(select(model).where(model.id.in_(select(parent).where(line.order_line_id.in_(ids))))):
                made.append({"kind": "invoices" if model is Invoice else "bills", "id": str(d.id), "number": d.number,
                             "status": d.status, "total": d.total})
    if o.kind == "quote":
        for so in db.scalars(select(Order).where(Order.org_id == o.org_id, Order.source_id == o.id)):
            made.append({"kind": "sales_order", "id": str(so.id), "number": so.number, "status": so.status, "total": so.total})
    return {**order_row(o), "notes": o.notes, "created_by": o.created_by, "source_id": str(o.source_id) if o.source_id else None,
            "contact_email": o.contact.email,
            "lines": [{"id": str(x.id), "item_id": str(x.item_id) if x.item_id else None, "description": x.description,
                       "quantity": _q(x.quantity), "unit_price": x.unit_price, "amount": x.amount, "tax": x.tax,
                       "tax_rate_id": str(x.tax_rate_id) if x.tax_rate_id else None,
                       "account_id": str(x.account_id) if x.account_id else None,
                       "received": _q(x.received), "invoiced": _q(x.invoiced),
                       "tracked": bool(x.item_id and (i := db.get(Item, x.item_id)) is not None and i.track_stock)}
                      for x in o.lines],
            "made": made, "approval": _approval_of(db, o)}


def _approval_of(db: Session, o: Order) -> dict | None:
    if o.kind != "purchase_order":
        return None
    from .approvals import approval_out, current

    a = current(db, o.org_id, "purchase_order", o.id)
    return approval_out(a) if a is not None else None


def _order(db: Session, person: Person, order_id: uuid.UUID, lock: bool = False) -> Order:
    q = select(Order).where(Order.id == order_id, Order.org_id == person.org_id)
    o = db.scalar(q.with_for_update() if lock else q)
    if o is None:
        raise problem(404, "not_found")
    return o


@router.get("/orders")
def orders(kind: OrderKind, status: str = "all", contact_id: uuid.UUID | None = None, q: str = "",
           limit: int = Query(300, ge=1, le=2000), person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(Order).where(Order.org_id == person.org_id, Order.kind == kind)
    if status == "active":
        query = query.where(Order.status.in_(("draft", "sent", "accepted", "open", "partial", "received")))
    elif status != "all":
        query = query.where(Order.status == status)
    if contact_id:
        query = query.where(Order.contact_id == contact_id)
    if q.strip():
        text = q.strip()[:80]
        match = Order.reference.ilike(f"%{text}%") | Order.contact_id.in_(
            select(Contact.id).where(Contact.org_id == person.org_id, Contact.name.ilike(f"%{text}%")))
        query = query.where(match | (Order.number == int(text)) if text.isdigit() else match)
    rows = [order_row(o) for o in db.scalars(query.order_by(Order.date.desc(), Order.number.desc()).limit(limit))]
    every = db.execute(select(Order.status, Order.total).where(Order.org_id == person.org_id, Order.kind == kind)).all()
    summary = {s: sum(t for st, t in every if st == s) for s in {st for st, _ in every}}
    return {"orders": rows, "summary": summary}


class OrderLineIn(BaseModel):
    item_id: uuid.UUID | None = None
    description: str = Field(default="", max_length=300)
    quantity: float = Field(default=1, gt=0, le=10**9)
    unit_price: int = Field(default=0, ge=0, le=10**13)
    account_id: uuid.UUID | None = None
    tax_rate_id: uuid.UUID | None = None


class OrderIn(BaseModel):
    kind: OrderKind
    contact_id: uuid.UUID
    date: date
    due_date: date | None = None
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[OrderLineIn] = Field(min_length=1, max_length=100)
    currency: str | None = Field(default=None, min_length=3, max_length=3)  # empty: the contact's, else the business's
    rate: float | None = Field(default=None, gt=0, le=10**9)  # empty: the rate of its date
    location_id: uuid.UUID | None = None  # where goods arrive (purchase) or leave from (sales); empty: the default


def _fill(db: Session, person: Person, o: Order, data: OrderIn) -> None:
    selling = o.kind != "purchase_order"
    contact = contact_of(db, person.org_id, data.contact_id, "contact_id", "customer" if selling else "vendor")
    o.contact_id, o.contact, o.date = contact.id, contact, data.date
    o.due_date = data.due_date
    if o.due_date and o.due_date < o.date:
        raise problem(422, "due_before_date", "due_date")
    o.reference, o.notes = clean(data.reference), clean(data.notes)
    business = db.get(Business, person.org_id)
    vat = business.vat_registered
    currency = (data.currency or contact.currency or business.currency).upper()
    if currency == business.currency:
        o.currency, o.rate = None, Decimal(1)
    else:
        from ..currency import CURRENCIES, rate_on

        if currency not in CURRENCIES:
            raise problem(422, "invalid", "currency")
        o.currency = currency
        o.rate = Decimal(str(data.rate)).quantize(Decimal("0.000001")) if data.rate else rate_on(db, person.org_id, currency, data.date)
    o.location_id = stock.location_of(db, person.org_id, data.location_id).id if data.location_id else None
    o.lines.clear()
    db.flush()
    for i, x in enumerate(data.lines):
        where = f"lines.{i}"
        item = db.get(Item, x.item_id) if x.item_id else None
        if x.item_id and (item is None or item.org_id != person.org_id):
            raise problem(422, "invalid", f"{where}.item_id")
        account_id = x.account_id or (item and (item.income_account_id if selling else item.expense_account_id))
        if account_id:
            account_of(db, person.org_id, account_id, f"{where}.account_id",
                       types=("income",) if selling else ("expense", "asset", "liability", "equity"))
        rate_id = x.tax_rate_id if x.tax_rate_id else (item.tax_rate_id if item and x.tax_rate_id is None else None)
        rate = db.get(TaxRate, rate_id) if rate_id else None
        if rate_id and (rate is None or rate.org_id != person.org_id):
            raise problem(422, "invalid", f"{where}.tax_rate_id")
        price = x.unit_price or (item and ((item.sale_price if selling else item.purchase_price) or 0)) or 0
        description = clean(x.description) or (item.name if item else None)
        if not description:
            raise problem(422, "description_required", f"{where}.description")
        try:
            quantity = Decimal(str(x.quantity)).quantize(stock.Q)
        except InvalidOperation:
            raise problem(422, "invalid", f"{where}.quantity") from None
        amount = line_amount(quantity, price)
        o.lines.append(OrderLine(org_id=person.org_id, position=i, item_id=item.id if item else None, description=description[:300],
                                 quantity=quantity, unit_price=price, account_id=account_id, tax_rate_id=rate.id if rate else None,
                                 amount=amount, tax=tax_on(amount, rate) if vat else 0, received=0, invoiced=0))
    o.subtotal = sum(x.amount for x in o.lines)
    o.tax = sum(x.tax for x in o.lines)
    o.total = o.subtotal + o.tax
    if o.total <= 0:
        raise problem(422, "total_zero", "lines")


def _new_order(db: Session, person: Person, kind: str) -> Order:
    b = db.scalar(select(Business).where(Business.id == person.org_id).with_for_update())
    setattr(b, SEQ[kind], getattr(b, SEQ[kind]) + 1)
    o = Order(org_id=person.org_id, kind=kind, number=getattr(b, SEQ[kind]), created_by=who(person),
              status="open" if kind == "sales_order" else "draft", subtotal=0, tax=0, total=0)
    db.add(o)
    return o


@router.post("/orders", status_code=201)
def add_order(data: OrderIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    o = _new_order(db, person, data.kind)
    _fill(db, person, o, data)
    audit(db, person.org_id, person.email, who(person), f"{data.kind}.saved", f"{NAME[data.kind]} {o.number} · {o.contact.name}", total=o.total,
          ref=f"/api/orders/{o.id}", id=str(o.id), number=o.number)
    db.commit()
    return order_out(db, o)


@router.get("/orders/{order_id}")
def get_order(order_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return order_out(db, _order(db, person, order_id))


def _untouched(o: Order) -> bool:
    return all(Decimal(x.received) == 0 and Decimal(x.invoiced) == 0 for x in o.lines)


@router.put("/orders/{order_id}")
def edit_order(order_id: uuid.UUID, data: OrderIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Changed while nothing was received, invoiced or billed on it (and it is not done or cancelled)."""
    o = _order(db, person, order_id, lock=True)
    if data.kind != o.kind:
        raise problem(422, "invalid", "kind")
    if o.status in ("done", "cancelled", "declined") or not _untouched(o):
        raise problem(409, "order_in_use")
    if o.kind == "purchase_order" and o.status != "draft":
        o.status = "draft"  # changed after approval: approved again
    _fill(db, person, o, data)
    db.commit()
    return order_out(db, o)


@router.delete("/orders/{order_id}", status_code=204)
def delete_order(order_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    o = _order(db, person, order_id, lock=True)
    if o.status not in ("draft", "sent", "open") or not _untouched(o):
        raise problem(409, "order_in_use")
    db.delete(o)
    db.commit()
    return Response(status_code=204)


class StatusIn(BaseModel):
    status: Literal["sent", "accepted", "declined", "open", "cancelled"]


ALLOWED = {
    "quote": {"sent": ("draft",), "accepted": ("draft", "sent"), "declined": ("draft", "sent"), "cancelled": ("draft", "sent", "accepted")},
    "sales_order": {"cancelled": ("open",)},
    "purchase_order": {"open": ("draft",), "sent": ("open",), "cancelled": ("draft", "open")},
}


def set_status(db: Session, person: Person, o: Order, status: str) -> None:
    allowed = ALLOWED[o.kind].get(status, ())
    if o.status not in allowed or (status == "cancelled" and not _untouched(o)):
        raise problem(409, "status_not_allowed", current=o.status)
    if o.kind == "purchase_order" and status == "sent":
        status = "open"  # a purchase order sent to the vendor stays open (waiting for the goods)
    if o.kind == "purchase_order" and o.status == "draft" and status == "open":
        from .approvals import check_and_record

        if not check_and_record(db, person, "purchase_order", o.id, o.total, f"{NAME[o.kind]} {o.number} · {o.contact.name}"):
            return  # waiting for the next approver
    o.status = status
    audit(db, person.org_id, person.email, who(person), f"{o.kind}.{status}", f"{NAME[o.kind]} {o.number} · {o.contact.name}", total=o.total,
          ref=f"/api/orders/{o.id}", id=str(o.id), number=o.number)


@router.post("/orders/{order_id}/status")
def change_status(order_id: uuid.UUID, data: StatusIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Quote: sent, accepted, declined. Purchase order: open (approved), sent. Any: cancelled while nothing was done on it."""
    o = _order(db, person, order_id, lock=True)
    set_status(db, person, o, data.status)
    db.commit()
    return order_out(db, o)


# ---------- goods received ----------

class ReceiveLineIn(BaseModel):
    line_id: uuid.UUID
    quantity: float = Field(gt=0, le=10**9)


class ReceiveIn(BaseModel):
    date: date
    lines: list[ReceiveLineIn] = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=300)
    location_id: uuid.UUID | None = None  # empty: the order's (or the default)
    bin: str | None = Field(default=None, max_length=20)


@router.post("/orders/{order_id}/receive")
def receive(order_id: uuid.UUID, data: ReceiveIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Goods received for a purchase order: stock up at the order's price, owed to the vendor once billed ("goods
    received, not billed" in the meantime). Lines that are not stock are just counted as received."""
    o = _order(db, person, order_id, lock=True)
    if o.kind != "purchase_order" or o.status not in ("open", "partial", "received"):
        raise problem(409, "not_open")
    lines = {x.id: x for x in o.lines}
    me, posting = who(person), []
    loc = stock.location_of(db, person.org_id, data.location_id or o.location_id)
    bin_code = stock.check_bin(db, loc, data.bin)
    for i, r in enumerate(data.lines):
        x = lines.get(r.line_id)
        if x is None:
            raise problem(422, "invalid", f"lines.{i}.line_id")
        qty = Decimal(str(r.quantity)).quantize(stock.Q)
        left = Decimal(x.quantity) - max(Decimal(x.received), Decimal(x.invoiced))
        if qty > left:
            raise problem(422, "more_than_ordered", f"lines.{i}.quantity", left=float(left))
        x.received = Decimal(x.received) + qty
        item = stock.tracked(db, x.item_id)
        if item is not None:
            value = stock.money(qty * Decimal(x.unit_price) * Decimal(o.rate or 1))  # in the business's currency
            stock.move(db, item, data.date, "receipt", qty, value, me, o.id, data.note or f"Purchase order {o.number}", loc, bin_code)
            posting.append((x.description, value))
    if posting:
        total = sum(v for _, v in posting)
        lines_out = [{"account": stock.stock_account(db, o.org_id), "debit": v, "description": d} for d, v in posting]
        lines_out.append({"account": stock.grni_account(db, o.org_id), "credit": total, "description": f"Purchase order {o.number}"})
        j = post(db, o.org_id, data.date, f"Goods received · purchase order {o.number} · {o.contact.name}", lines_out, me, "stock",
                 o.id, o.contact_id)
        stock.link(db, j.id)
    stock.order_status(o)
    audit(db, person.org_id, person.email, who(person), "purchase_order.received", f"{NAME[o.kind]} {o.number} · {o.contact.name}",
          lines=len(data.lines, ref=f"/api/orders/{o.id}", id=str(o.id), number=o.number))
    db.commit()
    return order_out(db, o)


# ---------- made into another document ----------

class ConvertIn(BaseModel):
    to: Literal["sales_order", "invoice", "bill"]
    date: Day | None = None


@router.post("/orders/{order_id}/convert")
def convert(order_id: uuid.UUID, data: ConvertIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A quote into a sales order or an invoice; a sales order into an invoice (what is left to invoice); a purchase
    order into a bill (goods received and not billed yet, or everything not billed when nothing is stock).
    The invoice or bill is a draft, to check and approve."""
    from .documents import DocIn, LineIn, add_document

    o = _order(db, person, order_id, lock=True)
    day = data.date or today()
    allowed = {"quote": ("sales_order", "invoice"), "sales_order": ("invoice",), "purchase_order": ("bill",)}[o.kind]
    if data.to not in allowed or o.status in ("cancelled", "declined", "done", "draft" if o.kind == "purchase_order" else "_"):
        raise problem(409, "status_not_allowed", current=o.status)
    if data.to == "sales_order":
        so = _new_order(db, person, "sales_order")
        _fill(db, person, so, OrderIn(kind="sales_order", contact_id=o.contact_id, date=day, reference=o.reference, notes=o.notes,
                                      currency=o.currency or db.get(Business, person.org_id).currency, location_id=o.location_id,
                                      lines=[OrderLineIn(item_id=x.item_id, description=x.description, quantity=_q(x.quantity),
                                                         unit_price=x.unit_price, account_id=x.account_id,
                                                         tax_rate_id=x.tax_rate_id) for x in o.lines]))
        so.source_id = o.id
        o.status = "done"
        db.commit()
        return {"kind": "orders", "id": str(so.id), "number": so.number}
    lines = []
    for x in o.lines:
        tracked = stock.tracked(db, x.item_id) is not None
        if o.kind == "purchase_order" and tracked and Decimal(x.received) > 0:
            qty = Decimal(x.received) - Decimal(x.invoiced)
        else:
            qty = Decimal(x.quantity) - Decimal(x.invoiced)
        if qty > 0:
            lines.append(LineIn(item_id=x.item_id, description=x.description, quantity=float(qty), unit_price=x.unit_price,
                                account_id=x.account_id, tax_rate_id=x.tax_rate_id, order_line_id=x.id))
    if not lines:
        raise problem(409, "nothing_left")
    kind = "invoices" if data.to == "invoice" else "bills"
    if o.kind == "quote":
        o.status = "done"
    doc = add_document(kind, DocIn(contact_id=o.contact_id, date=day, reference=o.reference if kind == "invoices" else None,
                                   notes=f"{NAME[o.kind]} {o.number}", lines=lines, location_id=o.location_id,
                                   currency=o.currency or db.get(Business, person.org_id).currency), False, person, db)
    return {"kind": kind, "id": doc["id"], "number": doc["number"]}


@router.get("/orders/{order_id}/pdf")
def order_pdf(order_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from .documents import invoice_pdf

    o = _order(db, person, order_id)
    pdf = invoice_pdf(db.get(Business, person.org_id), o, TITLE[o.kind], "Valid until" if o.kind == "quote" else "Expected")
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{o.kind.replace("_", "-")}-{o.number}.pdf"'})


# ---------- stock ----------

def stock_row(i: Item) -> dict:
    on_hand = Decimal(i.on_hand)
    return {"id": str(i.id), "name": i.name, "sku": i.sku, "on_hand": float(on_hand), "value": i.stock_value,
            "avg_cost": round(float(stock.avg_cost(i)), 2), "reorder_level": float(i.reorder_level) if i.reorder_level is not None else None,
            "low": i.reorder_level is not None and on_hand <= Decimal(i.reorder_level), "sale_price": i.sale_price,
            "purchase_price": i.purchase_price}


@router.get("/stock")
def stock_list(location_id: uuid.UUID | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Products whose stock is kept here: quantity, average cost and value; the total against the Stock account.
    location_id: the quantity at that location ("here")."""
    items = db.scalars(select(Item).where(Item.org_id == person.org_id, Item.track_stock.is_(True)).order_by(Item.name)).all()
    here: dict = {}
    if location_id:
        for i in items:
            stock.settle_slots(db, i)
        db.commit()
        here = dict(db.execute(select(stock.ItemStock.item_id, func.sum(stock.ItemStock.quantity))
                               .where(stock.ItemStock.org_id == person.org_id, stock.ItemStock.location_id == location_id)
                               .group_by(stock.ItemStock.item_id)).all())
    acc = stock.stock_account(db, person.org_id)
    d, c = balances(db, person.org_id, accounts=[acc.id]).get(acc.id, (0, 0))
    on_order = dict(db.execute(
        select(OrderLine.item_id, func.sum(OrderLine.quantity - OrderLine.received))
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.org_id == person.org_id, Order.kind == "purchase_order", Order.status.in_(("open", "partial")))
        .group_by(OrderLine.item_id)).all())
    rows = [{**stock_row(i), "on_order": float(on_order.get(i.id) or 0),
             **({"here": float(here.get(i.id) or 0)} if location_id else {})} for i in items]
    return {"items": rows, "total": sum(i.stock_value for i in items), "books": natural(acc, d, c)}


@router.get("/stock/{item_id}/moves")
def stock_moves(item_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    i = db.get(Item, item_id)
    if i is None or i.org_id != person.org_id:
        raise problem(404, "not_found")
    rows = db.scalars(select(StockMove).where(StockMove.item_id == i.id).order_by(StockMove.date.desc(), StockMove.created_at.desc())
                      .limit(500))
    return {"item": stock_row(i), "moves": [{"id": str(m.id), "date": m.date.isoformat(), "kind": m.kind, "quantity": float(m.quantity),
                                             "value": m.value, "note": m.note, "who": m.created_by} for m in rows]}


class AdjustIn(BaseModel):
    item_id: uuid.UUID
    date: date
    counted: float | None = Field(default=None, ge=0, le=10**9)  # the quantity counted (the stock becomes this)
    unit_cost: int | None = Field(default=None, ge=0, le=10**13)  # for stock found or opening stock; empty: the average cost
    opening: bool = False  # stock the business had before it used Nezal Finance (against opening balances)
    reason: str = Field(min_length=2, max_length=300)
    location_id: uuid.UUID | None = None  # counted here: the quantity at this location (and bin) becomes "counted"
    bin: str | None = Field(default=None, max_length=20)


@router.post("/stock/adjust")
def adjust(data: AdjustIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A count: the stock becomes the quantity counted. More than the books said: in at the unit cost given (or the
    average); less: out at the average cost. The difference goes to stock adjustments (or opening balances)."""
    i = db.get(Item, data.item_id, with_for_update=True)
    if i is None or i.org_id != person.org_id or not i.track_stock:
        raise problem(422, "invalid", "item_id")
    counted = Decimal(str(data.counted or 0)).quantize(stock.Q)
    loc = bin_code = None
    if data.location_id:
        loc = stock.location_of(db, person.org_id, data.location_id)
        bin_code = stock.check_bin(db, loc, data.bin)
        stock.settle_slots(db, i)
        q = select(func.coalesce(func.sum(stock.ItemStock.quantity), 0)).where(stock.ItemStock.item_id == i.id,
                                                                              stock.ItemStock.location_id == loc.id)
        here = Decimal(db.scalar(q.where(stock.ItemStock.bin == bin_code) if bin_code else q) or 0)
        diff = counted - here
    else:
        diff = counted - Decimal(i.on_hand)
    if diff == 0:
        raise problem(422, "no_change", "counted")
    me = who(person)
    if diff > 0:
        unit = Decimal(data.unit_cost) if data.unit_cost is not None else stock.avg_cost(i)
        if unit <= 0 and data.unit_cost is None:
            unit = Decimal(i.purchase_price or 0)
        value = stock.money(unit * diff)
        stock.move(db, i, data.date, "opening" if data.opening else "adjust", diff, value, me, None, data.reason, loc, bin_code)
    else:
        value = -stock.take_out(db, i, -diff, data.date, "adjust", me, None, data.reason, loc, bin_code or None)
    other = (db.scalar(select(stock.Account).where(stock.Account.org_id == person.org_id, stock.Account.key == "opening"))
             if data.opening else None) or stock.adjust_account(db, person.org_id)
    s_acc = stock.stock_account(db, person.org_id)
    if value:
        lines = ([{"account": s_acc, "debit": value}, {"account": other, "credit": value}] if value > 0
                 else [{"account": other, "debit": -value}, {"account": s_acc, "credit": -value}])
        j = post(db, person.org_id, data.date, f"Stock count · {i.name}: {data.reason}"[:300], lines, me, "stock", i.id)
        stock.link(db, j.id)
    audit(db, person.org_id, person.email, me, "stock.adjusted", i.name, counted=float(counted), value=value, reason=data.reason,
          ref=f"/api/stock/{i.id}/moves", item_id=str(i.id))
    db.commit()
    return stock_row(i)
