"""/api/tables, /api/bills, /api/kitchen and recipes: restaurants and bars.

- A bill is opened for a table (or a take-away name); items are added as guests order.
- "Send to kitchen" puts the new items for the kitchen (products marked "kitchen") on a ticket;
  the kitchen screen shows tickets oldest first and marks them ready, then done.
- An item not yet sent can be changed or removed by anyone; removing an item already sent
  needs an owner or administrator and a reason.
- Paying makes a receipt: for the whole bill, or for some items (split by items). Several
  people can also share one receipt with several payments (split equally). The bill closes
  when everything on it is paid.
- A dish with a recipe takes its ingredients out of stock when it is sold.
"""

import uuid
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import (
    Bill,
    BillItem,
    DiningTable,
    KitchenTicket,
    Product,
    ProductPack,
    RecipeLine,
    Sale,
    utcnow,
)
from ..stock import show
from .api import _clean, _get_branch, _get_product, problem, tenant_db
from .sales import BasketIn, PaymentIn, SaleIn, SaleLineIn, _build, _sale, record_sale

router = APIRouter(prefix="/api")

Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]


def _who(person: Person) -> str:
    return person.name[:120] or person.email[:120]


# ---------- tables ----------

class TableIn(BaseModel):
    branch_id: uuid.UUID
    name: str = Field(min_length=1, max_length=40)
    seats: int = Field(default=4, ge=1, le=100)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _table_out(t: DiningTable, bill: Bill | None = None) -> dict:
    return {"id": str(t.id), "branch_id": str(t.branch_id), "name": t.name, "seats": t.seats, "is_active": t.is_active,
            "bill": _bill_summary(bill) if bill else None}


def _bill_summary(b: Bill) -> dict:
    live = [i for i in b.items if i.status != "void"]
    return {"id": str(b.id), "label": b.label, "guests": b.guests, "opened_by": b.opened_by_name,
            "created_at": b.created_at.isoformat(), "items": len(live),
            "waiting": sum(1 for i in live if i.status == "new"),
            "table": b.table.name if b.table else None, "table_id": str(b.table_id) if b.table_id else None}


@router.get("/tables")
def list_tables(branch_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _get_branch(db, person, branch_id)
    tables = db.scalars(select(DiningTable).where(DiningTable.org_id == person.org_id, DiningTable.branch_id == branch_id)
                        .order_by(DiningTable.name)).all()
    open_bills = {b.table_id: b for b in db.scalars(select(Bill).where(
        Bill.org_id == person.org_id, Bill.branch_id == branch_id, Bill.status == "open", Bill.table_id.is_not(None)))}
    return [_table_out(t, open_bills.get(t.id)) for t in tables]


def _name_taken(db: Session, person: Person, data: TableIn, exclude=None) -> bool:
    query = select(DiningTable.id).where(DiningTable.org_id == person.org_id, DiningTable.branch_id == data.branch_id,
                                         func.lower(DiningTable.name) == data.name.lower())
    if exclude is not None:
        query = query.where(DiningTable.id != exclude)
    return db.scalar(query) is not None


@router.post("/tables", status_code=201)
def create_table(data: TableIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _get_branch(db, person, data.branch_id)
    if _name_taken(db, person, data):
        raise problem(409, "name_taken", "name")
    table = DiningTable(org_id=person.org_id, branch_id=data.branch_id, name=data.name, seats=data.seats,
                        is_active=data.is_active)
    db.add(table)
    db.commit()
    return _table_out(table)


@router.patch("/tables/{table_id}")
def update_table(table_id: uuid.UUID, data: TableIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    table = db.scalar(select(DiningTable).where(DiningTable.id == table_id, DiningTable.org_id == person.org_id))
    if table is None:
        raise problem(404, "not_found")
    data.branch_id = table.branch_id
    if _name_taken(db, person, data, exclude=table.id):
        raise problem(409, "name_taken", "name")
    table.name, table.seats, table.is_active = data.name, data.seats, data.is_active
    db.commit()
    return _table_out(table)


# ---------- bills ----------

def _get_bill(db: Session, person: Person, bill_id: uuid.UUID, lock: bool = False, open_only: bool = True) -> Bill:
    query = select(Bill).where(Bill.id == bill_id, Bill.org_id == person.org_id)
    bill = db.scalar(query.with_for_update() if lock else query)
    if bill is None:
        raise problem(404, "not_found")
    if open_only and bill.status != "open":
        raise problem(409, "bill_closed")
    return bill


def _table_free(db: Session, person: Person, table_id: uuid.UUID, branch_id: uuid.UUID) -> DiningTable:
    table = db.scalar(select(DiningTable).where(DiningTable.id == table_id, DiningTable.org_id == person.org_id,
                                                DiningTable.branch_id == branch_id))
    if table is None:
        raise problem(404, "not_found", "table_id")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"table:{table.id}"})
    if db.scalar(select(Bill.id).where(Bill.table_id == table.id, Bill.status == "open")) is not None:
        raise problem(409, "table_busy", "table_id")
    return table


def _remaining(item: BillItem) -> Decimal:
    return item.quantity - item.paid_quantity if item.status != "void" else Decimal(0)


def bill_out(db: Session, person: Person, bill: Bill) -> dict:
    """The bill with its items and what is left to pay at today's prices."""
    due_items = [i for i in bill.items if _remaining(i) > 0]
    priced: dict = {}
    total_due = 0
    if due_items:
        basket, _ = _build(db, person, BasketIn(branch_id=bill.branch_id, lines=[
            SaleLineIn(product_id=i.product_id, pack_id=i.pack_id, quantity=_remaining(i)) for i in due_items]),
            for_sale=False)
        priced = {i.id: line for i, line in zip(due_items, basket.lines)}
        total_due = basket.total
    sales = db.scalars(select(Sale).where(Sale.bill_id == bill.id).order_by(Sale.seq)).all()
    return {
        **_bill_summary(bill), "branch_id": str(bill.branch_id), "status": bill.status,
        "closed_at": bill.closed_at.isoformat() if bill.closed_at else None,
        "items": [{
            "id": str(i.id), "product_id": str(i.product_id), "name": i.product.name, "pack_id": str(i.pack_id) if i.pack_id else None,
            "pack_name": i.pack.name if i.pack else None, "quantity": show(i.quantity), "paid_quantity": show(i.paid_quantity),
            "remaining": show(_remaining(i)), "note": i.note, "status": i.status, "kitchen": i.product.kitchen,
            "void_reason": i.void_reason, "added_by": i.added_by_name,
            "unit_price": priced[i.id].unit_price if i.id in priced else None,
            "due": priced[i.id].total if i.id in priced else 0,
        } for i in bill.items],
        "due": total_due,
        "sales": [{"id": str(s.id), "number": s.number, "total": s.total, "created_at": s.created_at.isoformat()} for s in sales],
    }


class BillIn(BaseModel):
    branch_id: uuid.UUID
    table_id: uuid.UUID | None = None
    label: str | None = Field(default=None, max_length=80)  # e.g. "Take-away: Eric"
    guests: int = Field(default=1, ge=1, le=500)


@router.get("/bills")
def list_bills(branch_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Open bills at this branch, oldest first."""
    _get_branch(db, person, branch_id)
    rows = db.scalars(select(Bill).where(Bill.org_id == person.org_id, Bill.branch_id == branch_id,
                                         Bill.status == "open").order_by(Bill.created_at)).all()
    return [_bill_summary(b) for b in rows]


@router.post("/bills", status_code=201)
def open_bill(data: BillIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    branch = _get_branch(db, person, data.branch_id)
    if not branch.is_active:
        raise problem(409, "branch_inactive", "branch_id")
    if data.table_id is None and not (data.label or "").strip():
        raise problem(422, "table_or_name_required", "label")
    if data.table_id is not None:
        _table_free(db, person, data.table_id, data.branch_id)
    bill = Bill(org_id=person.org_id, branch_id=data.branch_id, table_id=data.table_id, label=_clean(data.label),
                guests=data.guests, status="open", opened_by_id=person.user_id, opened_by_name=_who(person))
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return bill_out(db, person, bill)


@router.get("/bills/{bill_id}")
def get_bill(bill_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return bill_out(db, person, _get_bill(db, person, bill_id, open_only=False))


class ItemIn(BaseModel):
    product_id: uuid.UUID
    pack_id: uuid.UUID | None = None
    quantity: Quantity = Decimal(1)
    note: str | None = Field(default=None, max_length=120)


class ItemsIn(BaseModel):
    items: list[ItemIn] = Field(min_length=1, max_length=100)


@router.post("/bills/{bill_id}/items")
def add_items(bill_id: uuid.UUID, data: ItemsIn, person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    bill = _get_bill(db, person, bill_id, lock=True)
    # Checks products, packs and quantities the same way the till does.
    _build(db, person, BasketIn(branch_id=bill.branch_id, lines=[
        SaleLineIn(product_id=i.product_id, pack_id=i.pack_id, quantity=i.quantity) for i in data.items]), for_sale=False)
    for i in data.items:
        bill.items.append(BillItem(org_id=person.org_id, product_id=i.product_id, pack_id=i.pack_id, quantity=i.quantity,
                                   paid_quantity=Decimal(0), note=_clean(i.note), status="new", added_by_name=_who(person),
                                   created_at=utcnow()))
    db.commit()
    db.refresh(bill)
    return bill_out(db, person, bill)


def _item(bill: Bill, item_id: uuid.UUID) -> BillItem:
    item = next((i for i in bill.items if i.id == item_id), None)
    if item is None:
        raise problem(404, "not_found")
    return item


class QuantityIn(BaseModel):
    quantity: Quantity
    note: str | None = Field(default=None, max_length=120)


@router.patch("/bills/{bill_id}/items/{item_id}")
def change_item(bill_id: uuid.UUID, item_id: uuid.UUID, data: QuantityIn, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    bill = _get_bill(db, person, bill_id, lock=True)
    item = _item(bill, item_id)
    if item.status != "new":
        raise problem(409, "already_sent")
    _build(db, person, BasketIn(branch_id=bill.branch_id, lines=[
        SaleLineIn(product_id=item.product_id, pack_id=item.pack_id, quantity=data.quantity)]), for_sale=False)
    item.quantity, item.note = data.quantity, _clean(data.note)
    db.commit()
    db.refresh(bill)
    return bill_out(db, person, bill)


class VoidIn(BaseModel):
    reason: str | None = Field(default=None, max_length=120)


@router.post("/bills/{bill_id}/items/{item_id}/void")
def void_item(bill_id: uuid.UUID, item_id: uuid.UUID, data: VoidIn, person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    bill = _get_bill(db, person, bill_id, lock=True)
    item = _item(bill, item_id)
    if item.status == "void":
        return bill_out(db, person, bill)
    if item.paid_quantity > 0:
        raise problem(409, "already_paid")
    if item.status == "sent":
        if not person.can_manage:
            raise problem(403, "managers_only")
        if not (data.reason or "").strip():
            raise problem(422, "reason_required", "reason")
    item.status, item.void_reason = "void", _clean(data.reason)
    _close_if_paid(bill)
    db.commit()
    db.refresh(bill)
    return bill_out(db, person, bill)


@router.post("/bills/{bill_id}/send")
def send_to_kitchen(bill_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """New items are sent; those for the kitchen go on a new ticket."""
    bill = _get_bill(db, person, bill_id, lock=True)
    new = [i for i in bill.items if i.status == "new"]
    if not new:
        raise problem(409, "nothing_to_send")
    ticket = None
    if any(i.product.kitchen for i in new):
        db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"ticket:{person.org_id}"})
        seq = (db.scalar(select(func.max(KitchenTicket.seq)).where(KitchenTicket.org_id == person.org_id)) or 0) + 1
        ticket = KitchenTicket(org_id=person.org_id, seq=seq, bill_id=bill.id, branch_id=bill.branch_id, status="new",
                               user_name=_who(person))
        db.add(ticket)
        db.flush()
    for i in new:
        i.status = "sent"
        if ticket is not None and i.product.kitchen:
            i.ticket_id = ticket.id
    db.commit()
    db.refresh(bill)
    return {**bill_out(db, person, bill), "ticket": ticket.seq if ticket else None}


class MoveIn(BaseModel):
    table_id: uuid.UUID


@router.post("/bills/{bill_id}/move")
def move_bill(bill_id: uuid.UUID, data: MoveIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    bill = _get_bill(db, person, bill_id, lock=True)
    _table_free(db, person, data.table_id, bill.branch_id)
    bill.table_id = data.table_id
    db.commit()
    db.refresh(bill)
    return bill_out(db, person, bill)


@router.post("/bills/{bill_id}/cancel")
def cancel_bill(bill_id: uuid.UUID, data: VoidIn, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    bill = _get_bill(db, person, bill_id, lock=True)
    if any(i.paid_quantity > 0 for i in bill.items):
        raise problem(409, "already_paid")
    if any(i.status == "sent" for i in bill.items):
        if not person.can_manage:
            raise problem(403, "managers_only")
        if not (data.reason or "").strip():
            raise problem(422, "reason_required", "reason")
    for i in bill.items:
        if i.status != "void":
            i.status, i.void_reason = "void", _clean(data.reason)
    bill.status, bill.closed_at = "cancelled", utcnow()
    db.commit()
    db.refresh(bill)
    return bill_out(db, person, bill)


def _close_if_paid(bill: Bill) -> None:
    live = [i for i in bill.items if i.status != "void"]
    if live and all(_remaining(i) <= 0 for i in live):
        bill.status, bill.closed_at = "closed", utcnow()


class PayItemIn(BaseModel):
    item_id: uuid.UUID
    quantity: Quantity


class PayBillIn(BaseModel):
    id: uuid.UUID  # the receipt's id, made by the screen: sending twice pays once
    items: list[PayItemIn] = Field(default_factory=list, max_length=200)  # empty: everything left to pay
    payments: list[PaymentIn] = Field(default_factory=list, max_length=10)
    coupon_code: str | None = Field(default=None, max_length=30)
    customer_id: uuid.UUID | None = None
    customer_name: str | None = Field(default=None, max_length=120)
    customer_phone: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=300)


@router.post("/bills/{bill_id}/pay", status_code=201)
def pay_bill(bill_id: uuid.UUID, data: PayBillIn, response: Response, person: Person = Depends(current_person),
             db: Session = Depends(tenant_db)):
    existing = db.scalar(select(Sale).where(Sale.id == data.id, Sale.org_id == person.org_id))
    if existing is not None:
        response.status_code = 200
        return {"sale": _sale(existing, db), "bill": bill_out(db, person, _get_bill(db, person, bill_id, open_only=False))}
    bill = _get_bill(db, person, bill_id, lock=True)
    wanted: list[tuple[BillItem, Decimal]] = []
    if data.items:
        for k, p in enumerate(data.items):
            item = _item(bill, p.item_id)
            if p.quantity > _remaining(item):
                raise problem(409, "more_than_left", f"items.{k}.quantity")
            wanted.append((item, p.quantity))
    else:
        wanted = [(i, _remaining(i)) for i in bill.items if _remaining(i) > 0]
    if not wanted:
        raise problem(409, "nothing_to_pay")
    sale_in = SaleIn(
        id=data.id, branch_id=bill.branch_id, payments=data.payments, coupon_code=data.coupon_code,
        customer_id=data.customer_id, customer_name=data.customer_name or bill.label,
        customer_phone=data.customer_phone, note=data.note or (f"{bill.table.name}" if bill.table else None),
        lines=[SaleLineIn(product_id=i.product_id, pack_id=i.pack_id, quantity=q) for i, q in wanted],
    )
    sale = record_sale(db, person, sale_in, bill_id=bill.id)
    for item, q in wanted:
        item.paid_quantity += q
    _close_if_paid(bill)
    db.commit()
    db.refresh(sale)
    db.refresh(bill)
    return {"sale": _sale(sale, db), "bill": bill_out(db, person, bill)}


# ---------- kitchen ----------

def ticket_out(t: KitchenTicket) -> dict:
    return {"id": str(t.id), "number": t.seq, "status": t.status, "created_at": t.created_at.isoformat(),
            "ready_at": t.ready_at.isoformat() if t.ready_at else None, "user_name": t.user_name,
            "table": t.bill.table.name if t.bill.table else None, "label": t.bill.label,
            "items": [{"name": i.product.name, "pack_name": i.pack.name if i.pack else None, "quantity": show(i.quantity),
                       "note": i.note, "void": i.status == "void"} for i in sorted(t.items, key=lambda i: i.created_at)]}


@router.get("/kitchen")
def kitchen(branch_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Tickets to prepare (new) and ready to serve, oldest first."""
    _get_branch(db, person, branch_id)
    rows = db.scalars(select(KitchenTicket).where(KitchenTicket.org_id == person.org_id,
                                                  KitchenTicket.branch_id == branch_id,
                                                  KitchenTicket.status.in_(("new", "ready")))
                      .order_by(KitchenTicket.created_at)).all()
    return [ticket_out(t) for t in rows]


@router.post("/kitchen/{ticket_id}/{status}")
def ticket_status(ticket_id: uuid.UUID, status: str, person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    if status not in ("ready", "done"):
        raise problem(404, "not_found")
    ticket = db.scalar(select(KitchenTicket).where(KitchenTicket.id == ticket_id, KitchenTicket.org_id == person.org_id)
                       .with_for_update())
    if ticket is None:
        raise problem(404, "not_found")
    ticket.status = status
    if status == "ready":
        ticket.ready_at = utcnow()
    db.commit()
    return ticket_out(ticket)


# ---------- recipes ----------

class RecipeLineIn(BaseModel):
    ingredient_id: uuid.UUID
    quantity: Quantity


class RecipeIn(BaseModel):
    lines: list[RecipeLineIn] = Field(max_length=50)  # empty: no recipe


def recipe_out(db: Session, product: Product) -> list[dict]:
    rows = db.scalars(select(RecipeLine).where(RecipeLine.product_id == product.id)).all()
    return sorted(({"ingredient_id": str(r.ingredient_id), "name": r.ingredient.name, "unit": r.ingredient.unit,
                    "quantity": show(r.quantity)} for r in rows), key=lambda r: r["name"])


@router.get("/products/{product_id}/recipe")
def get_recipe(product_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return recipe_out(db, _get_product(db, person, product_id))


@router.put("/products/{product_id}/recipe")
def set_recipe(product_id: uuid.UUID, data: RecipeIn, person: Person = Depends(manager),
               db: Session = Depends(tenant_db)):
    product = _get_product(db, person, product_id)
    seen = set()
    for k, line in enumerate(data.lines):
        if line.ingredient_id == product.id or line.ingredient_id in seen:
            raise problem(422, "bad_ingredient", f"lines.{k}.ingredient_id")
        _get_product(db, person, line.ingredient_id)
        if db.scalar(select(RecipeLine.id).where(RecipeLine.product_id == line.ingredient_id).limit(1)):
            raise problem(422, "ingredient_has_recipe", f"lines.{k}.ingredient_id")  # one level only
        seen.add(line.ingredient_id)
    if db.scalar(select(RecipeLine.id).where(RecipeLine.ingredient_id == product.id).limit(1)) and data.lines:
        raise problem(409, "used_as_ingredient")
    for r in db.scalars(select(RecipeLine).where(RecipeLine.product_id == product.id)):
        db.delete(r)
    db.flush()
    for line in data.lines:
        db.add(RecipeLine(org_id=person.org_id, product_id=product.id, ingredient_id=line.ingredient_id,
                          quantity=line.quantity))
    db.commit()
    return recipe_out(db, product)
