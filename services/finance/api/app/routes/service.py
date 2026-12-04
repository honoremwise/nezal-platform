"""Service management: customers' equipment (service items), service contracts, and service orders.

A service item is something of a customer's the business looks after (a generator, a vehicle), with its warranty.
A service contract charges a price each period (invoiced when due, as drafts to check) and covers labour, parts or
both, for the customer's items it names (all of them when it names none). A service order is a repair or visit: its
lines are labour, parts (products from stock) and other costs. What a warranty or contract covers is not billed.
Finishing it takes the parts out of stock (their cost to cost of goods sold); invoicing it makes a draft invoice of
the billable lines.
"""

import uuid
from datetime import date, timedelta
from datetime import date as Day
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import stock
from ..auth import Person, current_person
from ..models import (Business, Invoice, Item, Location, ServiceContract, ServiceItem, ServiceOrder, ServiceOrderLine,
                      TaxRate, utcnow)
from ..service import EMAIL, audit, by_key, clean, contact_of, line_amount, post, problem, tax_on, today
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api/service")
STEP = {"monthly": 1, "quarterly": 3, "yearly": 12}  # months


def add_months(day: date, months: int) -> date:
    """The same day so many months later (the month's last day when it has fewer days)."""
    import calendar

    m = day.month - 1 + months
    y, m = day.year + m // 12, m % 12 + 1
    return day.replace(year=y, month=m, day=min(day.day, calendar.monthrange(y, m)[1]))


def service_income(db: Session, org_id: uuid.UUID):
    return stock.keyed(db, org_id, "service_income", "Service income", "income", "income")


# ---------- service items ----------

def item_out(db: Session, s: ServiceItem, day: date | None = None) -> dict:
    kind, contract = coverage(db, s.org_id, s.contact_id, s, day or today())
    return {"id": str(s.id), "contact_id": str(s.contact_id), "contact": s.contact.name, "item_id": str(s.item_id) if s.item_id else None,
            "name": s.name, "serial": s.serial, "warranty_until": s.warranty_until.isoformat() if s.warranty_until else None,
            "place": s.place, "notes": s.notes, "is_active": s.is_active, "covered": kind,
            "contract": {"id": str(contract.id), "number": contract.number} if contract else None}


@router.get("/items")
def items(contact_id: uuid.UUID | None = None, q: str = "", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(ServiceItem).where(ServiceItem.org_id == person.org_id)
    if contact_id:
        query = query.where(ServiceItem.contact_id == contact_id)
    if q.strip():
        t = f"%{q.strip()[:80]}%"
        query = query.where(or_(ServiceItem.name.ilike(t), ServiceItem.serial.ilike(t)))
    return [item_out(db, s) for s in db.scalars(query.order_by(ServiceItem.name).limit(1000))]


class ItemIn(BaseModel):
    contact_id: uuid.UUID
    item_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=160)
    serial: str | None = Field(default=None, max_length=80)
    warranty_until: Day | None = None
    place: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=500)
    is_active: bool = True


def _apply_item(db: Session, person: Person, s: ServiceItem, data: ItemIn) -> None:
    c = contact_of(db, person.org_id, data.contact_id, "contact_id", "customer")
    if data.item_id:
        i = db.get(Item, data.item_id)
        if i is None or i.org_id != person.org_id:
            raise problem(422, "invalid", "item_id")
    s.contact_id, s.contact, s.item_id, s.name = c.id, c, data.item_id, data.name.strip()
    s.serial, s.warranty_until, s.place = clean(data.serial), data.warranty_until, clean(data.place)
    s.notes, s.is_active = clean(data.notes), data.is_active


@router.post("/items", status_code=201)
def add_item(data: ItemIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    s = ServiceItem(org_id=person.org_id)
    _apply_item(db, person, s, data)
    db.add(s)
    db.flush()
    db.commit()
    return item_out(db, s)


def _item(db: Session, person: Person, item_id) -> ServiceItem:
    s = db.get(ServiceItem, item_id) if item_id else None
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    return s


@router.put("/items/{item_id}")
def edit_item(item_id: uuid.UUID, data: ItemIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    s = _item(db, person, item_id)
    _apply_item(db, person, s, data)
    db.commit()
    return item_out(db, s)


@router.get("/items/{item_id}")
def get_item(item_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The item, with its service history."""
    s = _item(db, person, item_id)
    history = db.scalars(select(ServiceOrder).where(ServiceOrder.org_id == person.org_id, ServiceOrder.service_item_id == s.id)
                         .order_by(ServiceOrder.date.desc()).limit(200)).all()
    return {**item_out(db, s), "orders": [order_row(o) for o in history]}


# ---------- contracts ----------

def coverage(db: Session, org_id: uuid.UUID, contact_id: uuid.UUID, s: ServiceItem | None, day: date
             ) -> tuple[str | None, ServiceContract | None]:
    """"warranty" (all covered), "contract" (what it covers), or nothing."""
    if s is not None and s.warranty_until and s.warranty_until >= day:
        return "warranty", None
    for c in db.scalars(select(ServiceContract).where(ServiceContract.org_id == org_id, ServiceContract.contact_id == contact_id,
                                                      ServiceContract.status == "active", ServiceContract.starts <= day)
                        .order_by(ServiceContract.number)):
        if c.ends and c.ends < day:
            continue
        if not c.item_ids or (s is not None and str(s.id) in c.item_ids):
            return "contract", c
    return None, None


def contract_out(c: ServiceContract) -> dict:
    return {"id": str(c.id), "number": c.number, "contact_id": str(c.contact_id), "contact": c.contact.name,
            "description": c.description, "starts": c.starts.isoformat(), "ends": c.ends.isoformat() if c.ends else None,
            "period": c.period, "price": c.price, "tax_rate_id": str(c.tax_rate_id) if c.tax_rate_id else None,
            "next_invoice": c.next_invoice.isoformat() if c.next_invoice else None, "covers_labour": c.covers_labour,
            "covers_parts": c.covers_parts, "item_ids": c.item_ids, "status": c.status, "created_by": c.created_by}


@router.get("/contracts")
def contracts(status: Literal["active", "all"] = "active", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    q = select(ServiceContract).where(ServiceContract.org_id == person.org_id)
    if status == "active":
        q = q.where(ServiceContract.status == "active")
    rows = db.scalars(q.order_by(ServiceContract.number.desc())).all()
    due = sum(1 for c in rows if c.status == "active" and c.next_invoice and c.next_invoice <= today())
    return {"contracts": [contract_out(c) for c in rows], "due": due}


class ContractIn(BaseModel):
    contact_id: uuid.UUID
    description: str = Field(min_length=2, max_length=300)
    starts: Day
    ends: Day | None = None
    period: Literal["monthly", "quarterly", "yearly"] = "monthly"
    price: int = Field(ge=0, le=10**13)
    tax_rate_id: uuid.UUID | None = None
    covers_labour: bool = True
    covers_parts: bool = False
    item_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


def _apply_contract(db: Session, person: Person, c: ServiceContract, data: ContractIn) -> None:
    contact = contact_of(db, person.org_id, data.contact_id, "contact_id", "customer")
    if data.ends and data.ends < data.starts:
        raise problem(422, "ends_before_start", "ends")
    if data.tax_rate_id:
        t = db.get(TaxRate, data.tax_rate_id)
        if t is None or t.org_id != person.org_id:
            raise problem(422, "invalid", "tax_rate_id")
    for k, i in enumerate(data.item_ids):
        s = db.get(ServiceItem, i)
        if s is None or s.org_id != person.org_id or s.contact_id != contact.id:
            raise problem(422, "invalid", f"item_ids.{k}")
    started = c.next_invoice is not None and c.starts and c.next_invoice != c.starts
    c.contact_id, c.contact, c.description = contact.id, contact, data.description.strip()
    c.starts, c.ends, c.period, c.price, c.tax_rate_id = data.starts, data.ends, data.period, data.price, data.tax_rate_id
    c.covers_labour, c.covers_parts, c.item_ids = data.covers_labour, data.covers_parts, [str(x) for x in data.item_ids]
    if not started:
        c.next_invoice = data.starts if data.price > 0 else None


@router.post("/contracts", status_code=201)
def add_contract(data: ContractIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    b = db.scalar(select(Business).where(Business.id == person.org_id).with_for_update())
    b.service_contract_seq += 1
    c = ServiceContract(org_id=person.org_id, number=b.service_contract_seq, status="active", created_by=who(person))
    _apply_contract(db, person, c, data)
    db.add(c)
    audit(db, person.org_id, person.email, who(person), "service_contract.saved", f"Contract {c.number} · {c.contact.name}", price=c.price)
    db.commit()
    return contract_out(c)


def _contract(db: Session, person: Person, contract_id: uuid.UUID) -> ServiceContract:
    c = db.get(ServiceContract, contract_id)
    if c is None or c.org_id != person.org_id:
        raise problem(404, "not_found")
    return c


@router.put("/contracts/{contract_id}")
def edit_contract(contract_id: uuid.UUID, data: ContractIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    c = _contract(db, person, contract_id)
    if c.status != "active":
        raise problem(409, "contract_not_active")
    _apply_contract(db, person, c, data)
    db.commit()
    return contract_out(c)


class ContractStatusIn(BaseModel):
    status: Literal["ended", "cancelled", "active"]


@router.post("/contracts/{contract_id}/status")
def contract_status(contract_id: uuid.UUID, data: ContractStatusIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    c = _contract(db, person, contract_id)
    c.status = data.status
    if data.status != "active":
        c.next_invoice = None
    audit(db, person.org_id, person.email, who(person), f"service_contract.{data.status}", f"Contract {c.number}")
    db.commit()
    return contract_out(c)


class DueIn(BaseModel):
    until: Day | None = None


@router.post("/contracts/invoice-due")
def invoice_due(data: DueIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A draft invoice for each period due up to the day (today), for every active contract (at most 12 periods each)."""
    from .documents import DocIn, LineIn, add_document

    until = data.until or today()
    made = []
    rows = db.scalars(select(ServiceContract).where(ServiceContract.org_id == person.org_id, ServiceContract.status == "active",
                                                    ServiceContract.next_invoice.is_not(None), ServiceContract.next_invoice <= until)
                      .order_by(ServiceContract.number)).all()
    account = service_income(db, person.org_id)
    for c in rows:
        for _ in range(12):
            day = c.next_invoice
            if day is None or day > until:
                break
            end = add_months(day, STEP[c.period]) - timedelta(days=1)
            c.next_invoice = add_months(day, STEP[c.period])
            if c.ends and c.next_invoice > c.ends:
                c.status, c.next_invoice = "ended", None
            label = f"{c.description} · contract {c.number} · {day:%d %b %Y} to {(min(end, c.ends) if c.ends else end):%d %b %Y}"
            doc = add_document("invoices", DocIn(contact_id=c.contact_id, date=day, reference=f"Contract {c.number}",
                                                 lines=[LineIn(description=label[:300], quantity=1, unit_price=c.price,
                                                               account_id=account.id, tax_rate_id=c.tax_rate_id)]),
                               False, person, db)
            made.append({"contract": c.number, "invoice_id": doc["id"], "number": doc["number"], "date": day.isoformat(),
                         "total": doc["total"]})
    return {"invoices": made}


# ---------- service orders ----------

def order_row(o: ServiceOrder) -> dict:
    return {"id": str(o.id), "number": o.number, "contact_id": str(o.contact_id), "contact": o.contact.name,
            "service_item_id": str(o.service_item_id) if o.service_item_id else None, "date": o.date.isoformat(),
            "due_date": o.due_date.isoformat() if o.due_date else None, "problem": o.problem, "priority": o.priority,
            "status": o.status, "assigned_to": o.assigned_to, "covered": o.covered,
            "billable": sum(x.amount + x.tax for x in o.lines if x.billable),
            "late": o.status in ("open", "in_progress") and o.due_date is not None and o.due_date < today()}


def order_out(db: Session, o: ServiceOrder) -> dict:
    s = db.get(ServiceItem, o.service_item_id) if o.service_item_id else None
    loc = db.get(Location, o.location_id) if o.location_id else None
    inv = db.get(Invoice, o.invoice_id) if o.invoice_id else None
    return {**order_row(o), "resolution": o.resolution, "location_id": str(o.location_id) if o.location_id else None,
            "location": loc.name if loc else None, "contract_id": str(o.contract_id) if o.contract_id else None,
            "service_item": s.name if s else None, "serial": s.serial if s else None, "created_by": o.created_by,
            "finished_at": o.finished_at.isoformat() if o.finished_at else None,
            "invoice": {"id": str(inv.id), "number": inv.number, "status": inv.status, "total": inv.total} if inv else None,
            "lines": [{"id": str(x.id), "kind": x.kind, "item_id": str(x.item_id) if x.item_id else None, "description": x.description,
                       "quantity": float(x.quantity), "unit_price": x.unit_price, "amount": x.amount, "tax": x.tax,
                       "tax_rate_id": str(x.tax_rate_id) if x.tax_rate_id else None, "billable": x.billable} for x in o.lines],
            "total": sum(x.amount + x.tax for x in o.lines)}


@router.get("/orders")
def orders(status: Literal["active", "all", "open", "in_progress", "finished", "invoiced", "cancelled"] = "active",
           mine: bool = False, limit: int = Query(300, ge=1, le=2000), person: Person = Depends(current_person),
           db: Session = Depends(tenant_db)):
    q = select(ServiceOrder).where(ServiceOrder.org_id == person.org_id)
    if status == "active":
        q = q.where(ServiceOrder.status.in_(("open", "in_progress", "finished")))
    elif status != "all":
        q = q.where(ServiceOrder.status == status)
    if mine:
        q = q.where(ServiceOrder.assigned_to == person.email.lower())
    rows = db.scalars(q.order_by(ServiceOrder.number.desc()).limit(limit)).all()
    return [order_row(o) for o in rows]


class SLineIn(BaseModel):
    kind: Literal["labour", "part", "other"] = "labour"
    item_id: uuid.UUID | None = None
    description: str = Field(default="", max_length=300)
    quantity: float = Field(default=1, gt=0, le=10**9)
    unit_price: int | None = Field(default=None, ge=0, le=10**13)
    tax_rate_id: uuid.UUID | None = None
    billable: bool | None = None  # empty: unless the warranty or contract covers it


class SOrderIn(BaseModel):
    contact_id: uuid.UUID
    service_item_id: uuid.UUID | None = None
    date: date
    due_date: Day | None = None
    problem: str = Field(min_length=2, max_length=1000)
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    assigned_to: str | None = Field(default=None, max_length=254)
    location_id: uuid.UUID | None = None
    lines: list[SLineIn] = Field(default_factory=list, max_length=100)


def _fill(db: Session, person: Person, o: ServiceOrder, data: SOrderIn) -> None:
    contact = contact_of(db, person.org_id, data.contact_id, "contact_id", "customer")
    s = None
    if data.service_item_id:
        s = _item(db, person, data.service_item_id)
        if s.contact_id != contact.id:
            raise problem(422, "invalid", "service_item_id")
    if data.due_date and data.due_date < data.date:
        raise problem(422, "due_before_date", "due_date")
    email = (clean(data.assigned_to) or "").lower() or None
    if email and not EMAIL.match(email):
        raise problem(422, "invalid", "assigned_to")
    o.contact_id, o.contact, o.service_item_id, o.date, o.due_date = contact.id, contact, s.id if s else None, data.date, data.due_date
    o.problem, o.priority, o.assigned_to = data.problem.strip(), data.priority, email
    o.location_id = stock.location_of(db, person.org_id, data.location_id).id if data.location_id else None
    kind, contract = coverage(db, person.org_id, contact.id, s, data.date)
    o.covered, o.contract_id = kind, contract.id if contract else None
    vat = db.get(Business, person.org_id).vat_registered
    o.lines.clear()
    db.flush()
    for k, x in enumerate(data.lines):
        where = f"lines.{k}"
        item = db.get(Item, x.item_id) if x.item_id else None
        if x.item_id and (item is None or item.org_id != person.org_id):
            raise problem(422, "invalid", f"{where}.item_id")
        if x.kind == "part" and item is None:
            raise problem(422, "part_needs_product", f"{where}.item_id")
        rate_id = x.tax_rate_id or (item.tax_rate_id if item else None)
        rate = db.get(TaxRate, rate_id) if rate_id else None
        if rate_id and (rate is None or rate.org_id != person.org_id):
            raise problem(422, "invalid", f"{where}.tax_rate_id")
        price = x.unit_price if x.unit_price is not None else ((item.sale_price or 0) if item else 0)
        description = clean(x.description) or (item.name if item else None)
        if not description:
            raise problem(422, "description_required", f"{where}.description")
        free = kind == "warranty" or (kind == "contract" and ((x.kind == "labour" and contract.covers_labour)
                                                              or (x.kind == "part" and contract.covers_parts)))
        quantity = Decimal(str(x.quantity)).quantize(stock.Q)
        amount = line_amount(quantity, price)
        o.lines.append(ServiceOrderLine(org_id=person.org_id, position=k, kind=x.kind, item_id=item.id if item else None,
                                        description=description[:300], quantity=quantity, unit_price=price, amount=amount,
                                        tax=tax_on(amount, rate) if vat else 0, tax_rate_id=rate.id if rate else None,
                                        billable=x.billable if x.billable is not None else not free))


@router.post("/orders", status_code=201)
def add_order(data: SOrderIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    b = db.scalar(select(Business).where(Business.id == person.org_id).with_for_update())
    b.service_order_seq += 1
    o = ServiceOrder(org_id=person.org_id, number=b.service_order_seq, status="open", created_by=who(person))
    db.add(o)
    _fill(db, person, o, data)
    audit(db, person.org_id, person.email, who(person), "service_order.saved", f"Service order {o.number} · {o.contact.name}")
    if o.assigned_to and o.assigned_to != person.email.lower():
        _tell_assigned(db, o)
    db.commit()
    return order_out(db, o)


def _tell_assigned(db: Session, o: ServiceOrder) -> None:
    from .. import notify

    notify.queue(db, o.org_id, o.assigned_to, f"Service order {o.number}: {o.contact.name}",
                 f"You are assigned service order {o.number} for {o.contact.name} ({o.priority}).\n\n{o.problem}\n\n"
                 "Open Nezal Finance, Service, to see it.", "service_order", f"service:{o.id}:{o.assigned_to}")


def _order(db: Session, person: Person, order_id: uuid.UUID, lock: bool = False) -> ServiceOrder:
    q = select(ServiceOrder).where(ServiceOrder.id == order_id, ServiceOrder.org_id == person.org_id)
    o = db.scalar(q.with_for_update() if lock else q)
    if o is None:
        raise problem(404, "not_found")
    return o


@router.get("/orders/{order_id}")
def get_order(order_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    o = _order(db, person, order_id)
    if o.status == "invoiced" and o.invoice_id and db.get(Invoice, o.invoice_id) is None:  # its draft invoice was deleted
        o.status, o.invoice_id = "finished", None
        db.commit()
    return order_out(db, o)


@router.put("/orders/{order_id}")
def edit_order(order_id: uuid.UUID, data: SOrderIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Changed while open or in progress."""
    o = _order(db, person, order_id, lock=True)
    if o.status not in ("open", "in_progress"):
        raise problem(409, "status_not_allowed", current=o.status)
    before = o.assigned_to
    _fill(db, person, o, data)
    if o.assigned_to and o.assigned_to != before and o.assigned_to != person.email.lower():
        _tell_assigned(db, o)
    db.commit()
    return order_out(db, o)


class SStatusIn(BaseModel):
    status: Literal["open", "in_progress", "cancelled"]


@router.post("/orders/{order_id}/status")
def order_status(order_id: uuid.UUID, data: SStatusIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    o = _order(db, person, order_id, lock=True)
    if o.status not in ("open", "in_progress"):
        raise problem(409, "status_not_allowed", current=o.status)
    o.status = data.status
    audit(db, person.org_id, person.email, who(person), f"service_order.{data.status}", f"Service order {o.number}")
    db.commit()
    return order_out(db, o)


class FinishIn(BaseModel):
    date: date
    resolution: str = Field(min_length=2, max_length=1000)


@router.post("/orders/{order_id}/finish")
def finish(order_id: uuid.UUID, data: FinishIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Done: the parts used leave stock (their cost to cost of goods sold, billed or not)."""
    o = _order(db, person, order_id, lock=True)
    if o.status not in ("open", "in_progress"):
        raise problem(409, "status_not_allowed", current=o.status)
    me, label = who(person), f"Service order {o.number} · {o.contact.name}"
    loc = db.get(Location, o.location_id) if o.location_id else None
    lines, total = [], 0
    for x in o.lines:
        item = stock.tracked(db, x.item_id) if x.kind == "part" else None
        if item is None:
            continue
        cost = stock.take_out(db, item, Decimal(x.quantity), data.date, "service", me, o.id, label, loc)
        total += cost
        lines.append({"account": stock.stock_account(db, o.org_id), "credit": cost, "description": x.description})
    if total:
        lines.insert(0, {"account": stock.cogs_account(db, o.org_id), "debit": total, "description": f"Parts used · {label}"[:300]})
        j = post(db, o.org_id, data.date, f"Parts used · {label}"[:300], lines, me, "service", o.id, o.contact_id)
        o.journal_id = j.id
        stock.link(db, j.id)
    o.status, o.resolution, o.finished_at = "finished", data.resolution.strip(), utcnow()
    audit(db, person.org_id, person.email, me, "service_order.finished", label, parts_cost=total, ref=f"/api/service/orders/{o.id}",
          id=str(o.id), number=o.number)
    db.commit()
    return order_out(db, o)


class InvoiceIn(BaseModel):
    date: Day | None = None


@router.post("/orders/{order_id}/invoice")
def invoice(order_id: uuid.UUID, data: InvoiceIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A draft invoice of the billable lines (parts already left stock when the order was finished)."""
    from .documents import DocIn, LineIn, add_document

    o = _order(db, person, order_id, lock=True)
    if o.status != "finished":
        raise problem(409, "status_not_allowed", current=o.status)
    billable = [x for x in o.lines if x.billable and x.amount > 0]
    if not billable:
        raise problem(409, "nothing_to_bill")
    income = service_income(db, o.org_id)
    lines = []
    for x in billable:
        item = db.get(Item, x.item_id) if x.item_id else None
        account = (item.income_account_id if item and item.income_account_id else
                   (by_key(db, o.org_id, "sales").id if x.kind == "part" else income.id))
        lines.append(LineIn(description=x.description, quantity=float(x.quantity), unit_price=x.unit_price, account_id=account,
                            tax_rate_id=x.tax_rate_id))
    s = db.get(ServiceItem, o.service_item_id) if o.service_item_id else None
    o.status = "invoiced"
    doc = add_document("invoices", DocIn(contact_id=o.contact_id, date=data.date or today(), reference=f"Service order {o.number}",
                                         notes=((f"{s.name}{' · ' + s.serial if s and s.serial else ''}: " if s else "") + (o.resolution or ""))[:1000],
                                         lines=lines), False, person, db)
    o.invoice_id = uuid.UUID(doc["id"])
    audit(db, person.org_id, person.email, who(person), "service_order.invoiced", f"Service order {o.number}", invoice=doc["number"],
          ref=f"/api/invoices/{doc['id']}", id=str(o.id))
    db.commit()
    return order_out(db, o)

