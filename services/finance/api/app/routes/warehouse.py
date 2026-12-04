"""Warehouses: locations and their bins, where each product is, transfers, and what to buy or make next.

A location is a place stock is kept (a warehouse, a shop, a van); one is the default. A location may keep its stock by
bin (shelf). Goods received, bought, sold, counted, made or used on a service order happen at a location (the
document's, or the default one). A transfer moves goods between locations or bins: nothing changes in the books (the
value and average cost are the product's).
"""

import uuid
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import stock
from ..auth import Person, current_person
from ..models import Bin, Bom, Item, ItemStock, Location, Order, OrderLine, ProductionOrder, StockMove
from ..service import audit, clean, problem
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


def location_out(db: Session, loc: Location) -> dict:
    bins = db.scalars(select(Bin).where(Bin.location_id == loc.id).order_by(Bin.code)).all()
    units, kinds = db.execute(select(func.coalesce(func.sum(ItemStock.quantity), 0), func.count(func.distinct(ItemStock.item_id)))
                              .where(ItemStock.location_id == loc.id, ItemStock.quantity > 0)).one()
    return {"id": str(loc.id), "code": loc.code, "name": loc.name, "address": loc.address, "is_default": loc.is_default,
            "uses_bins": loc.uses_bins, "is_active": loc.is_active, "units": float(units or 0), "products": kinds or 0,
            "bins": [{"id": str(b.id), "code": b.code, "note": b.note, "is_active": b.is_active} for b in bins]}


@router.get("/locations")
def locations(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    stock.default_location(db, person.org_id)  # every business has one
    for i in db.scalars(select(Item).where(Item.org_id == person.org_id, Item.track_stock.is_(True), Item.on_hand != 0)):
        stock.settle_slots(db, i)
    db.commit()
    rows = db.scalars(select(Location).where(Location.org_id == person.org_id).order_by(Location.is_default.desc(), Location.code)).all()
    return [location_out(db, x) for x in rows]


class LocationIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    is_default: bool = False
    uses_bins: bool = False
    is_active: bool = True


def _apply(db: Session, person: Person, loc: Location, data: LocationIn) -> None:
    code = data.code.strip().upper()
    q = select(Location.id).where(Location.org_id == person.org_id, Location.code == code)
    if loc.id:
        q = q.where(Location.id != loc.id)
    if db.scalar(q):
        raise problem(409, "duplicate_code", "code")
    if not data.is_active and loc.id and db.scalar(select(func.sum(ItemStock.quantity)).where(ItemStock.location_id == loc.id)):
        raise problem(409, "location_has_stock")
    if not data.uses_bins and loc.uses_bins and loc.id and db.scalar(
            select(ItemStock.id).where(ItemStock.location_id == loc.id, ItemStock.bin != "", ItemStock.quantity != 0).limit(1)):
        raise problem(409, "bins_have_stock")
    loc.code, loc.name, loc.address = code, data.name.strip(), clean(data.address)
    loc.uses_bins, loc.is_active = data.uses_bins, data.is_active
    if data.is_default and data.is_active:
        for other in db.scalars(select(Location).where(Location.org_id == person.org_id, Location.is_default.is_(True))):
            other.is_default = False
        loc.is_default = True
    elif loc.is_default and not data.is_active:
        raise problem(409, "default_location")


@router.post("/locations", status_code=201)
def add_location(data: LocationIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    stock.default_location(db, person.org_id)
    loc = Location(org_id=person.org_id, is_default=False)
    _apply(db, person, loc, data)
    db.add(loc)
    audit(db, person.org_id, person.email, who(person), "location.saved", f"{loc.code} {loc.name}")
    db.commit()
    return location_out(db, loc)


def _location(db: Session, person: Person, location_id: uuid.UUID) -> Location:
    loc = db.get(Location, location_id)
    if loc is None or loc.org_id != person.org_id:
        raise problem(404, "not_found")
    return loc


@router.put("/locations/{location_id}")
def edit_location(location_id: uuid.UUID, data: LocationIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    loc = _location(db, person, location_id)
    _apply(db, person, loc, data)
    audit(db, person.org_id, person.email, who(person), "location.saved", f"{loc.code} {loc.name}")
    db.commit()
    return location_out(db, loc)


class BinIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=120)


@router.post("/locations/{location_id}/bins", status_code=201)
def add_bins(location_id: uuid.UUID, data: list[BinIn], person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """One or more bins (A-01, A-02...); a location given bins keeps its stock by bin."""
    loc = _location(db, person, location_id)
    if not data or len(data) > 500:
        raise problem(422, "invalid", "bins")
    have = set(db.scalars(select(Bin.code).where(Bin.location_id == loc.id)))
    for i, b in enumerate(data):
        code = b.code.strip().upper()
        if code in have:
            raise problem(409, "duplicate_code", f"{i}.code", code=code)
        have.add(code)
        db.add(Bin(org_id=person.org_id, location_id=loc.id, code=code, note=clean(b.note), is_active=True))
    loc.uses_bins = True
    db.commit()
    return location_out(db, loc)


@router.delete("/locations/{location_id}/bins/{bin_id}", status_code=204)
def remove_bin(location_id: uuid.UUID, bin_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    loc = _location(db, person, location_id)
    b = db.get(Bin, bin_id)
    if b is None or b.location_id != loc.id:
        raise problem(404, "not_found")
    if db.scalar(select(ItemStock.id).where(ItemStock.location_id == loc.id, ItemStock.bin == b.code, ItemStock.quantity != 0).limit(1)):
        raise problem(409, "bin_has_stock")
    db.delete(b)
    db.commit()
    return Response(status_code=204)


# ---------- where things are ----------

@router.get("/locations/{location_id}/stock")
def location_stock(location_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Every product at this location, by bin, with its value at average cost."""
    loc = _location(db, person, location_id)
    rows = db.execute(select(ItemStock, Item).join(Item, Item.id == ItemStock.item_id)
                      .where(ItemStock.location_id == loc.id, ItemStock.quantity != 0).order_by(Item.name, ItemStock.bin)).all()
    out = [{"item_id": str(i.id), "name": i.name, "sku": i.sku, "bin": s.bin or None, "quantity": float(s.quantity),
            "value": stock.money(stock.avg_cost(i) * Decimal(s.quantity))} for s, i in rows]
    return {"location": location_out(db, loc), "rows": out, "value": sum(x["value"] for x in out)}


@router.get("/stock/{item_id}/where")
def item_where(item_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    i = db.get(Item, item_id)
    if i is None or i.org_id != person.org_id:
        raise problem(404, "not_found")
    stock.settle_slots(db, i)
    db.commit()
    names = {x.id: x for x in db.scalars(select(Location).where(Location.org_id == person.org_id))}
    return [{"location_id": str(s.location_id), "location": names[s.location_id].name, "code": names[s.location_id].code,
             "bin": s.bin or None, "quantity": float(s.quantity)} for s in stock.where(db, i)]


class TransferIn(BaseModel):
    item_id: uuid.UUID
    quantity: float = Field(gt=0, le=10**9)
    date: date
    from_location_id: uuid.UUID
    from_bin: str | None = Field(default=None, max_length=20)
    to_location_id: uuid.UUID
    to_bin: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)


@router.post("/stock/transfer")
def transfer(data: TransferIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Goods moved between locations or bins: the quantity leaves one place and arrives at the other at its average
    cost; the product's value and the books do not change."""
    i = db.get(Item, data.item_id, with_for_update=True)
    if i is None or i.org_id != person.org_id or not i.track_stock:
        raise problem(422, "invalid", "item_id")
    src = stock.location_of(db, person.org_id, data.from_location_id, "from_location_id")
    dst = stock.location_of(db, person.org_id, data.to_location_id, "to_location_id")
    src_bin = stock.check_bin(db, src, data.from_bin, "from_bin")
    dst_bin = stock.check_bin(db, dst, data.to_bin, "to_bin")
    if src.id == dst.id and src_bin == dst_bin:
        raise problem(422, "same_place", "to_location_id")
    qty = Decimal(str(data.quantity)).quantize(stock.Q)
    me, note = who(person), clean(data.note) or f"{src.code}{'/' + src_bin if src_bin else ''} → {dst.code}{'/' + dst_bin if dst_bin else ''}"
    tid = uuid.uuid4()
    value = stock.take_out(db, i, qty, data.date, "transfer", me, tid, note, src, src_bin or None)
    stock.move(db, i, data.date, "transfer", qty, value, me, tid, note, dst, dst_bin)
    db.info.pop("stock_moves", None)
    audit(db, person.org_id, person.email, me, "stock.transferred", i.name, quantity=float(qty), from_=src.code, to=dst.code,
          ref=f"/api/stock/{i.id}/where", item_id=str(i.id))
    db.commit()
    return item_where(i.id, person, db)


# ---------- planning: what to buy or make ----------

@router.get("/stock/plan")
def plan(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Products at or below their reorder level, counting what is already ordered from vendors and being made: how many
    to buy (no bill of materials) or make (one), up to twice the reorder level, and whether the components are there."""
    items = db.scalars(select(Item).where(Item.org_id == person.org_id, Item.track_stock.is_(True), Item.reorder_level.is_not(None),
                                          Item.is_active.is_(True)).order_by(Item.name)).all()
    on_order = dict(db.execute(
        select(OrderLine.item_id, func.sum(OrderLine.quantity - OrderLine.received)).join(Order, Order.id == OrderLine.order_id)
        .where(Order.org_id == person.org_id, Order.kind == "purchase_order", Order.status.in_(("draft", "open", "partial")))
        .group_by(OrderLine.item_id)).all())
    making = dict(db.execute(select(ProductionOrder.item_id, func.sum(ProductionOrder.quantity))
                             .where(ProductionOrder.org_id == person.org_id, ProductionOrder.status.in_(("planned", "released")))
                             .group_by(ProductionOrder.item_id)).all())
    boms = {b.item_id: b for b in db.scalars(select(Bom).where(Bom.org_id == person.org_id, Bom.is_active.is_(True)))}
    rows = []
    for i in items:
        level = Decimal(i.reorder_level)
        coming = Decimal(on_order.get(i.id) or 0) + Decimal(making.get(i.id) or 0)
        projected = Decimal(i.on_hand) + coming
        if projected > level:
            continue
        need = (level * 2 - projected).quantize(stock.Q) if level > 0 else (Decimal(1) - projected).quantize(stock.Q)
        bom = boms.get(i.id)
        short = []
        if bom is not None:
            for x in bom.lines:
                c = db.get(Item, x.item_id)
                want = (Decimal(x.quantity) * need / Decimal(bom.output_quantity) * (1 + Decimal(x.scrap_percent) / 100)).quantize(stock.Q)
                if c is not None and Decimal(c.on_hand) < want:
                    short.append({"item_id": str(c.id), "name": c.name, "need": float(want), "on_hand": float(c.on_hand)})
        rows.append({"item_id": str(i.id), "name": i.name, "sku": i.sku, "on_hand": float(i.on_hand), "reorder_level": float(level),
                     "coming": float(coming), "suggest": "make" if bom else "buy", "quantity": float(need),
                     "unit_cost": round(float(stock.avg_cost(i)) or float(i.purchase_price or 0), 2), "short": short})
    return rows


@router.get("/stock/moves")
def all_moves(location_id: uuid.UUID | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The latest 300 movements (at a location)."""
    q = select(StockMove, Item).join(Item, Item.id == StockMove.item_id).where(StockMove.org_id == person.org_id)
    if location_id:
        q = q.where(StockMove.location_id == location_id)
    names = {x.id: x.code for x in db.scalars(select(Location).where(Location.org_id == person.org_id))}
    return [{"id": str(m.id), "date": m.date.isoformat(), "item": i.name, "item_id": str(i.id), "kind": m.kind,
             "quantity": float(m.quantity), "value": m.value, "location": names.get(m.location_id), "bin": m.bin, "note": m.note,
             "who": m.created_by}
            for m, i in db.execute(q.order_by(StockMove.date.desc(), StockMove.created_at.desc()).limit(300))]
