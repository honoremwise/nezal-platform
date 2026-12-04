"""Manufacturing: bills of materials and production orders.

A bill of materials says what it takes to make a batch of a product: components (products whose stock is kept here,
with an allowance for scrap) and the labour and overhead of the batch. A production order makes a quantity of the
product at a location: planned, released to the floor, then finished. Finishing takes the components out of stock at
their average cost (the quantities planned, or those really used) and puts the product in at that cost plus labour and
overhead; labour and overhead are credited to "Production costs applied", against the wages and costs already in the
books, so they become part of the stock's value instead of an expense.
"""

import uuid
from datetime import date
from datetime import date as Day
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import stock
from ..auth import Person, current_person
from ..models import Bom, BomLine, Business, Item, Location, ProductionOrder
from ..service import audit, clean, post, problem
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


def applied_account(db: Session, org_id: uuid.UUID):
    return stock.keyed(db, org_id, "production_applied", "Production costs applied", "expense", "cost_of_sales")


def _stock_item(db: Session, person: Person, item_id: uuid.UUID, where: str) -> Item:
    i = db.get(Item, item_id)
    if i is None or i.org_id != person.org_id or not i.track_stock:
        raise problem(422, "not_a_stock_product", where)
    return i


# ---------- bills of materials ----------

def bom_out(db: Session, b: Bom) -> dict:
    item = db.get(Item, b.item_id)
    lines, cost = [], Decimal(0)
    for x in b.lines:
        c = db.get(Item, x.item_id)
        unit = stock.avg_cost(c) or Decimal(c.purchase_price or 0)
        q = Decimal(x.quantity) * (1 + Decimal(x.scrap_percent) / 100)
        cost += unit * q
        lines.append({"id": str(x.id), "item_id": str(x.item_id), "name": c.name, "sku": c.sku, "quantity": float(x.quantity),
                      "scrap_percent": float(x.scrap_percent), "unit_cost": round(float(unit), 2), "on_hand": float(c.on_hand)})
    batch = stock.money(cost) + b.labour_cost + b.overhead_cost
    out_q = Decimal(b.output_quantity)
    can = min((Decimal(db.get(Item, x.item_id).on_hand) / (Decimal(x.quantity) * (1 + Decimal(x.scrap_percent) / 100))
               for x in b.lines if Decimal(x.quantity) > 0), default=Decimal(0))
    return {"id": str(b.id), "item_id": str(b.item_id), "name": item.name, "sku": item.sku, "output_quantity": float(out_q),
            "labour_cost": b.labour_cost, "overhead_cost": b.overhead_cost, "notes": b.notes, "is_active": b.is_active,
            "lines": lines, "materials_cost": stock.money(cost), "batch_cost": batch,
            "unit_cost": round(float(Decimal(batch) / out_q), 2) if out_q else 0,
            "can_make": float((can.to_integral_value(rounding="ROUND_FLOOR") * out_q).quantize(stock.Q)) if b.lines else 0,
            "on_hand": float(item.on_hand)}


@router.get("/boms")
def boms(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Bom).join(Item, Item.id == Bom.item_id).where(Bom.org_id == person.org_id).order_by(Item.name)).all()
    return [bom_out(db, b) for b in rows]


@router.get("/boms/{item_id}")
def bom(item_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    b = db.scalar(select(Bom).where(Bom.org_id == person.org_id, Bom.item_id == item_id))
    if b is None:
        raise problem(404, "not_found")
    return bom_out(db, b)


class BomLineIn(BaseModel):
    item_id: uuid.UUID
    quantity: float = Field(gt=0, le=10**9)
    scrap_percent: float = Field(default=0, ge=0, le=100)


class BomIn(BaseModel):
    output_quantity: float = Field(default=1, gt=0, le=10**9)
    labour_cost: int = Field(default=0, ge=0, le=10**13)
    overhead_cost: int = Field(default=0, ge=0, le=10**13)
    notes: str | None = Field(default=None, max_length=500)
    is_active: bool = True
    lines: list[BomLineIn] = Field(min_length=1, max_length=100)


@router.put("/boms/{item_id}")
def save_bom(item_id: uuid.UUID, data: BomIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """The product's bill of materials (made or replaced). A product is not its own component."""
    item = _stock_item(db, person, item_id, "item_id")
    b = db.scalar(select(Bom).where(Bom.org_id == person.org_id, Bom.item_id == item.id))
    if b is None:
        b = Bom(org_id=person.org_id, item_id=item.id)
        db.add(b)
    b.output_quantity = Decimal(str(data.output_quantity)).quantize(stock.Q)
    b.labour_cost, b.overhead_cost, b.notes, b.is_active = data.labour_cost, data.overhead_cost, clean(data.notes), data.is_active
    b.lines.clear()
    db.flush()
    seen = set()
    for k, x in enumerate(data.lines):
        c = _stock_item(db, person, x.item_id, f"lines.{k}.item_id")
        if c.id == item.id or c.id in seen:
            raise problem(422, "invalid", f"lines.{k}.item_id")
        if _uses(db, c.id, item.id):
            raise problem(422, "bom_loop", f"lines.{k}.item_id")
        seen.add(c.id)
        b.lines.append(BomLine(org_id=person.org_id, position=k, item_id=c.id, quantity=Decimal(str(x.quantity)).quantize(stock.Q),
                               scrap_percent=Decimal(str(x.scrap_percent)).quantize(Decimal("0.01"))))
    audit(db, person.org_id, person.email, who(person), "bom.saved", item.name, lines=len(data.lines))
    db.commit()
    return bom_out(db, b)


def _uses(db: Session, product_id: uuid.UUID, target: uuid.UUID, depth: int = 0) -> bool:
    """Whether product_id's own bill of materials uses target (at any depth): it would be made of itself."""
    if depth > 20:
        return True
    b = db.scalar(select(Bom).where(Bom.item_id == product_id))
    return b is not None and any(x.item_id == target or _uses(db, x.item_id, target, depth + 1) for x in b.lines)


@router.delete("/boms/{item_id}", status_code=204)
def remove_bom(item_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    b = db.scalar(select(Bom).where(Bom.org_id == person.org_id, Bom.item_id == item_id))
    if b is None:
        raise problem(404, "not_found")
    db.delete(b)
    db.commit()
    return Response(status_code=204)


# ---------- production orders ----------

def order_out(db: Session, o: ProductionOrder, full: bool = False) -> dict:
    item = db.get(Item, o.item_id)
    loc = db.get(Location, o.location_id) if o.location_id else None
    out = {"id": str(o.id), "number": o.number, "item_id": str(o.item_id), "item": item.name, "quantity": float(o.quantity),
           "date": o.date.isoformat(), "due_date": o.due_date.isoformat() if o.due_date else None, "status": o.status,
           "location_id": str(o.location_id) if o.location_id else None, "location": loc.name if loc else None,
           "produced": float(o.produced), "output_value": o.output_value, "consumed_value": o.consumed_value,
           "labour_cost": o.labour_cost, "overhead_cost": o.overhead_cost, "notes": o.notes, "created_by": o.created_by,
           "finished_on": o.finished_on.isoformat() if o.finished_on else None, "journal_id": str(o.journal_id) if o.journal_id else None}
    if full:
        comps, est = [], Decimal(0)
        for c in o.components:
            i = db.get(Item, uuid.UUID(c["item_id"]))
            unit = stock.avg_cost(i) or Decimal(i.purchase_price or 0)
            est += unit * Decimal(str(c["quantity"]))
            here = None
            if o.status in ("planned", "released"):
                stock.settle_slots(db, i)
                here = float(sum((Decimal(s.quantity) for s in stock.where(db, i)
                                  if loc is None or s.location_id == loc.id), Decimal(0)))
            comps.append({**c, "unit_cost": round(float(unit), 2), "available": here,
                          "short": here is not None and here < float(c["quantity"])})
        out["components"] = comps
        out["estimated_cost"] = stock.money(est) + o.labour_cost + o.overhead_cost
    return out


@router.get("/production")
def production(status: Literal["active", "all", "planned", "released", "finished", "cancelled"] = "active",
               limit: int = Query(300, ge=1, le=2000), person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    q = select(ProductionOrder).where(ProductionOrder.org_id == person.org_id)
    if status == "active":
        q = q.where(ProductionOrder.status.in_(("planned", "released")))
    elif status != "all":
        q = q.where(ProductionOrder.status == status)
    return [order_out(db, o) for o in db.scalars(q.order_by(ProductionOrder.number.desc()).limit(limit))]


class ProductionIn(BaseModel):
    item_id: uuid.UUID
    quantity: float = Field(gt=0, le=10**9)
    date: date
    due_date: Day | None = None
    location_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=500)


@router.post("/production", status_code=201)
def add_production(data: ProductionIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Planned from the product's bill of materials: components, labour and overhead for the quantity."""
    item = _stock_item(db, person, data.item_id, "item_id")
    b = db.scalar(select(Bom).where(Bom.org_id == person.org_id, Bom.item_id == item.id, Bom.is_active.is_(True)))
    if b is None or not b.lines:
        raise problem(422, "no_bom", "item_id")
    qty = Decimal(str(data.quantity)).quantize(stock.Q)
    batches = qty / Decimal(b.output_quantity)
    comps = []
    for x in b.lines:
        c = db.get(Item, x.item_id)
        need = (Decimal(x.quantity) * batches * (1 + Decimal(x.scrap_percent) / 100)).quantize(stock.Q)
        comps.append({"item_id": str(c.id), "name": c.name, "quantity": float(need)})
    loc = stock.location_of(db, person.org_id, data.location_id)
    biz = db.scalar(select(Business).where(Business.id == person.org_id).with_for_update())
    biz.production_seq += 1
    o = ProductionOrder(org_id=person.org_id, number=biz.production_seq, item_id=item.id, quantity=qty, location_id=loc.id,
                        date=data.date, due_date=data.due_date, status="planned", components=comps,
                        labour_cost=stock.money(Decimal(b.labour_cost) * batches),
                        overhead_cost=stock.money(Decimal(b.overhead_cost) * batches),
                        produced=0, consumed_value=0, output_value=0, notes=clean(data.notes), created_by=who(person))
    db.add(o)
    db.flush()
    audit(db, person.org_id, person.email, who(person), "production.planned", f"Production {o.number} · {item.name}", quantity=float(qty))
    db.commit()
    return order_out(db, o, True)


def _po(db: Session, person: Person, order_id: uuid.UUID, lock: bool = False) -> ProductionOrder:
    q = select(ProductionOrder).where(ProductionOrder.id == order_id, ProductionOrder.org_id == person.org_id)
    o = db.scalar(q.with_for_update() if lock else q)
    if o is None:
        raise problem(404, "not_found")
    return o


@router.get("/production/{order_id}")
def get_production(order_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    out = order_out(db, _po(db, person, order_id), True)
    db.commit()
    return out


class StatusIn(BaseModel):
    status: Literal["released", "planned", "cancelled"]


@router.post("/production/{order_id}/status")
def production_status(order_id: uuid.UUID, data: StatusIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    o = _po(db, person, order_id, lock=True)
    allowed = {"released": ("planned",), "planned": ("released",), "cancelled": ("planned", "released")}[data.status]
    if o.status not in allowed:
        raise problem(409, "status_not_allowed", current=o.status)
    o.status = data.status
    audit(db, person.org_id, person.email, who(person), f"production.{data.status}", f"Production {o.number}")
    db.commit()
    return order_out(db, o, True)


class UsedIn(BaseModel):
    item_id: uuid.UUID
    quantity: float = Field(ge=0, le=10**9)


class FinishIn(BaseModel):
    date: date
    produced: float | None = Field(default=None, gt=0, le=10**9)  # empty: the quantity planned
    used: list[UsedIn] | None = None  # empty: the components planned (scaled to what was produced)
    labour_cost: int | None = Field(default=None, ge=0, le=10**13)
    overhead_cost: int | None = Field(default=None, ge=0, le=10**13)


@router.post("/production/{order_id}/finish")
def finish(order_id: uuid.UUID, data: FinishIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Components out at their average cost, the product in at their cost plus labour and overhead, in one journal."""
    o = _po(db, person, order_id, lock=True)
    if o.status not in ("planned", "released"):
        raise problem(409, "status_not_allowed", current=o.status)
    item = db.get(Item, o.item_id, with_for_update=True)
    loc = db.get(Location, o.location_id) if o.location_id else None
    produced = Decimal(str(data.produced)).quantize(stock.Q) if data.produced else Decimal(o.quantity)
    share = produced / Decimal(o.quantity)
    planned = {c["item_id"]: Decimal(str(c["quantity"])) for c in o.components}
    if data.used is not None:
        used = {}
        for k, u in enumerate(data.used):
            if str(u.item_id) not in planned:
                raise problem(422, "invalid", f"used.{k}.item_id")
            used[str(u.item_id)] = Decimal(str(u.quantity)).quantize(stock.Q)
        used = {k: used.get(k, Decimal(0)) for k in planned}
    else:
        used = {k: (v * share).quantize(stock.Q) for k, v in planned.items()}
    me, label = who(person), f"Production {o.number} · {item.name}"
    consumed, lines = 0, []
    s_acc = stock.stock_account(db, o.org_id)
    for c in o.components:
        q = used[c["item_id"]]
        if q <= 0:
            continue
        comp = db.get(Item, uuid.UUID(c["item_id"]), with_for_update=True)
        cost = stock.take_out(db, comp, q, data.date, "consume", me, o.id, label, loc)
        consumed += cost
        lines.append({"account": s_acc, "credit": cost, "description": f"{comp.name} × {float(q):g}"[:300]})
    labour = o.labour_cost if data.labour_cost is None else data.labour_cost
    overhead = o.overhead_cost if data.overhead_cost is None else data.overhead_cost
    if data.produced and data.labour_cost is None:
        labour, overhead = stock.money(Decimal(o.labour_cost) * share), stock.money(Decimal(o.overhead_cost) * share)
    applied = labour + overhead
    value = consumed + applied
    stock.move(db, item, data.date, "produce", produced, value, me, o.id, label, loc)
    lines.insert(0, {"account": s_acc, "debit": value, "description": f"{item.name} × {float(produced):g}"[:300]})
    if applied:
        lines.append({"account": applied_account(db, o.org_id), "credit": applied, "description": "Labour and overhead"})
    if value:
        j = post(db, o.org_id, data.date, label, lines, me, "production", o.id)
        o.journal_id = j.id
        stock.link(db, j.id)
    o.status, o.produced, o.consumed_value, o.output_value = "finished", produced, consumed, value
    o.labour_cost, o.overhead_cost, o.finished_on = labour, overhead, data.date
    audit(db, person.org_id, person.email, me, "production.finished", label, produced=float(produced), value=value,
          ref=f"/api/production/{o.id}", id=str(o.id), item_id=str(item.id))
    db.commit()
    return order_out(db, o, True)


@router.post("/production/{order_id}/undo")
def undo_production(order_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A finished production order taken back (made by mistake): the product out, the components back, the journal
    reversed; the order is then cancelled (plan a new one). Refused once the product made was sold or used."""
    from ..models import Journal
    from ..service import reverse, today

    o = _po(db, person, order_id, lock=True)
    if o.status != "finished":
        raise problem(409, "status_not_allowed", current=o.status)
    me = who(person)
    stock.undo(db, o.id, today(), me, f"Production {o.number} taken back")
    if o.journal_id:
        reverse(db, db.get(Journal, o.journal_id), today(), me, f"Production {o.number} taken back")
    db.info.pop("stock_moves", None)
    o.status = "cancelled"
    audit(db, person.org_id, person.email, me, "production.undone", f"Production {o.number}")
    db.commit()
    return order_out(db, o, True)

