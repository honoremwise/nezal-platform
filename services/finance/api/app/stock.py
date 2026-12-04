"""Stock kept in the books, at average cost.

A product that tracks stock has a quantity on hand and what that quantity cost in all (stock_value); its average cost is
the one divided by the other. Goods in (received for a purchase order, bought on a bill, counted in) add their cost;
goods out (sold on an invoice, counted out) take the average cost, which goes to cost of goods sold. Every movement is a
StockMove, and the Stock account in the books always equals the value of all products: each movement posts the same
amount.

Purchase orders: goods received are posted at the order's price (stock up, "goods received, not billed" up); the bill
then clears "goods received, not billed", and any difference between the bill's price and the order's goes to stock.

Locations and bins: each product's quantity is also kept per location (and bin, in locations that use bins) in
ItemStock; a location never goes below zero either. The value and average cost are the product's, wherever it is, so
moving goods between locations changes nothing in the books. Stock a product had before locations existed is at the
default location (created by itself, "MAIN").
"""

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Account, Bin, Item, ItemStock, Location, Order, OrderLine, StockMove
from .service import next_code, problem

Q = Decimal("0.001")


def keyed(db: Session, org_id: uuid.UUID, key: str, name: str, kind: str, detail: str) -> Account:
    """An account the books use by itself, made when the business does not have it yet."""
    a = db.scalar(select(Account).where(Account.org_id == org_id, Account.key == key))
    if a is None:
        a = Account(org_id=org_id, code=next_code(db, org_id, kind), name=name, type=kind, detail=detail, key=key, is_active=True)
        db.add(a)
        db.flush()
    return a


def stock_account(db: Session, org_id: uuid.UUID) -> Account:
    return keyed(db, org_id, "stock", "Stock", "asset", "current_asset")


def grni_account(db: Session, org_id: uuid.UUID) -> Account:
    return keyed(db, org_id, "grni", "Goods received, not billed", "liability", "current_liability")


def cogs_account(db: Session, org_id: uuid.UUID) -> Account:
    return keyed(db, org_id, "cogs", "Cost of goods sold", "expense", "cost_of_sales")


def adjust_account(db: Session, org_id: uuid.UUID) -> Account:
    return keyed(db, org_id, "stock_adjust", "Stock adjustments", "expense", "cost_of_sales")


def money(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def avg_cost(item: Item) -> Decimal:
    return Decimal(item.stock_value) / Decimal(item.on_hand) if item.on_hand and Decimal(item.on_hand) > 0 else Decimal(0)


def tracked(db: Session, item_id: uuid.UUID | None) -> Item | None:
    if item_id is None:
        return None
    item = db.get(Item, item_id, with_for_update=True)
    return item if item is not None and item.track_stock else None


def default_location(db: Session, org_id: uuid.UUID) -> Location:
    loc = db.scalar(select(Location).where(Location.org_id == org_id, Location.is_active.is_(True))
                    .order_by(Location.is_default.desc(), Location.code).limit(1))
    if loc is None:
        loc = db.scalar(select(Location).where(Location.org_id == org_id, Location.code == "MAIN"))
        if loc is None:
            loc = Location(org_id=org_id, code="MAIN", name="Main store", is_default=True, uses_bins=False, is_active=True)
            db.add(loc)
            db.flush()
        else:
            loc.is_active, loc.is_default = True, True
    return loc


def location_of(db: Session, org_id: uuid.UUID, location_id, where: str = "location_id") -> Location:
    """The location given (active, this business's), or the default one."""
    if not location_id:
        return default_location(db, org_id)
    loc = db.get(Location, location_id)
    if loc is None or loc.org_id != org_id or not loc.is_active:
        raise problem(422, "invalid", where)
    return loc


def check_bin(db: Session, loc: Location, code: str | None, where: str = "bin") -> str:
    """A bin of the location ("" when it does not use bins, or none was named)."""
    code = (code or "").strip().upper()
    if not code:
        return ""
    if not loc.uses_bins or db.scalar(select(Bin).where(Bin.location_id == loc.id, Bin.code == code, Bin.is_active.is_(True))) is None:
        raise problem(422, "invalid", where)
    return code


def settle_slots(db: Session, item: Item) -> None:
    """Stock from before locations: put at the default location (once)."""
    have = db.scalar(select(func.coalesce(func.sum(ItemStock.quantity), 0)).where(ItemStock.item_id == item.id))
    missing = Decimal(item.on_hand) - Decimal(have or 0)
    if missing != 0:
        _slot(db, item, default_location(db, item.org_id).id, "").quantity += missing


def _slot(db: Session, item: Item, location_id: uuid.UUID, bin_code: str) -> ItemStock:
    slot = db.scalar(select(ItemStock).where(ItemStock.item_id == item.id, ItemStock.location_id == location_id,
                                             ItemStock.bin == bin_code).with_for_update())
    if slot is None:
        slot = ItemStock(org_id=item.org_id, item_id=item.id, location_id=location_id, bin=bin_code, quantity=Decimal(0))
        db.add(slot)
        db.flush()
    return slot


def where(db: Session, item: Item) -> list[ItemStock]:
    return db.scalars(select(ItemStock).where(ItemStock.item_id == item.id, ItemStock.quantity != 0)
                      .order_by(ItemStock.location_id, ItemStock.bin)).all()


def _made(db: Session, m: StockMove) -> StockMove:
    db.add(m)
    db.info.setdefault("stock_moves", []).append(m)
    return m


def link(db: Session, journal_id: uuid.UUID) -> None:
    """The stock movements made since the last link: posted by this journal."""
    for m in db.info.pop("stock_moves", []):
        if m.journal_id is None:
            m.journal_id = journal_id


def move(db: Session, item: Item, day: date, kind: str, quantity: Decimal, value: int, who: str,
         source_id: uuid.UUID | None = None, note: str | None = None, location: Location | None = None,
         bin_code: str | None = None) -> StockMove:
    """Quantity and value in (positive) or out (negative), at a location (the default one when none is given) and bin
    (out without a bin: from the location's bins, emptiest last). Never below zero, for the product or the location."""
    quantity = Decimal(quantity).quantize(Q)
    on_hand = Decimal(item.on_hand) + quantity
    if on_hand < 0:
        raise problem(409, "not_enough_stock", item=item.name, on_hand=float(item.on_hand))
    note = (note or None) and note[:300]
    if quantity == 0:  # a change of value only (a bill's price against its order's)
        item.stock_value = item.stock_value + value
        return _made(db, StockMove(org_id=item.org_id, item_id=item.id, date=day, kind=kind, quantity=quantity, value=value,
                                   source_id=source_id, note=note, created_by=who[:120]))
    settle_slots(db, item)
    loc = location or default_location(db, item.org_id)
    if quantity > 0 or bin_code:
        parts = [(bin_code or "", quantity)]
        if quantity < 0:
            slot = _slot(db, item, loc.id, bin_code or "")
            if Decimal(slot.quantity) < -quantity:
                raise problem(409, "not_enough_stock_here", item=item.name, location=loc.name, bin=bin_code or None,
                              on_hand=float(slot.quantity))
    else:
        slots = db.scalars(select(ItemStock).where(ItemStock.item_id == item.id, ItemStock.location_id == loc.id,
                                                   ItemStock.quantity > 0)
                           .order_by(ItemStock.quantity.desc(), ItemStock.bin).with_for_update()).all()
        if sum((Decimal(x.quantity) for x in slots), Decimal(0)) < -quantity:
            raise problem(409, "not_enough_stock_here", item=item.name, location=loc.name,
                          on_hand=float(sum((Decimal(x.quantity) for x in slots), Decimal(0))))
        parts, left = [], -quantity
        for x in slots:
            take = min(Decimal(x.quantity), left)
            if take > 0:
                parts.append((x.bin, -take))
                left -= take
    item.on_hand = on_hand
    item.stock_value = item.stock_value + value
    if on_hand == 0:
        item.stock_value = 0 if abs(item.stock_value) <= 1 else item.stock_value  # rounding left over when all is gone
    first, given = None, 0
    for k, (code, qty) in enumerate(parts):
        _slot(db, item, loc.id, code).quantity += qty
        part_value = value - given if k == len(parts) - 1 else money(Decimal(value) * qty / quantity)
        given += part_value
        m = _made(db, StockMove(org_id=item.org_id, item_id=item.id, date=day, kind=kind, quantity=qty, value=part_value,
                                source_id=source_id, location_id=loc.id, bin=code or None, note=note, created_by=who[:120]))
        first = first or m
    if quantity < 0 and item.reorder_level is not None and on_hand <= Decimal(item.reorder_level) < on_hand - quantity:
        from . import webhooks

        webhooks.emit(db, item.org_id, "stock.low", f"/api/stock/{item.id}/moves",
                      {"item_id": str(item.id), "item": item.name, "on_hand": float(on_hand), "reorder_level": float(item.reorder_level)})
    return first


def take_out(db: Session, item: Item, quantity: Decimal, day: date, kind: str, who: str, source_id=None, note=None,
             location: Location | None = None, bin_code: str | None = None) -> int:
    """Goods out at average cost (all that is left: all its value). Returns the cost (the movement: db.info["last_stock_move"])."""
    quantity = Decimal(quantity).quantize(Q)
    if quantity > Decimal(item.on_hand):
        raise problem(409, "not_enough_stock", item=item.name, on_hand=float(item.on_hand))
    cost = item.stock_value if quantity == Decimal(item.on_hand) else money(avg_cost(item) * quantity)
    db.info["last_stock_move"] = move(db, item, day, kind, -quantity, -cost, who, source_id, note, location, bin_code)
    return cost


def undo(db: Session, source_id: uuid.UUID, day: date, who: str, note: str) -> None:
    """What a voided document did to stock, undone (goods come back, or go out again), where it happened."""
    for m in db.scalars(select(StockMove).where(StockMove.source_id == source_id, StockMove.kind != "undo")).all():
        item = db.get(Item, m.item_id, with_for_update=True)
        if item is None:
            continue
        if Decimal(m.quantity) > 0 and Decimal(item.on_hand) < Decimal(m.quantity):
            raise problem(409, "stock_already_used", item=item.name)
        loc = db.get(Location, m.location_id) if m.location_id else None
        try:
            move(db, item, day, "undo", -Decimal(m.quantity), -m.value, who, source_id, note, loc, m.bin or None)
        except Exception as e:
            if getattr(e, "status_code", 0) == 409 and Decimal(m.quantity) > 0:
                raise problem(409, "stock_already_used", item=item.name) from None
            raise


# ---------- orders ----------

def order_status(o: Order) -> None:
    """What the order's lines say: invoiced (or billed) in full: done; goods all in: received; some: partial."""
    if o.status in ("draft", "cancelled", "declined") or o.kind == "quote":
        return
    lines = [x for x in o.lines if Decimal(x.quantity) > 0]
    if lines and all(Decimal(x.invoiced) >= Decimal(x.quantity) for x in lines):
        o.status = "done"
    elif o.kind == "purchase_order" and lines and all(Decimal(x.received) >= Decimal(x.quantity) for x in lines):
        o.status = "received"
    elif any(Decimal(x.invoiced) > 0 or Decimal(x.received) > 0 for x in lines):
        o.status = "partial"
    else:
        o.status = "open"


def order_line(db: Session, org_id: uuid.UUID, line_id, kinds: tuple[str, ...], where: str) -> OrderLine:
    x = db.get(OrderLine, line_id) if line_id else None
    if x is None or x.org_id != org_id:
        raise problem(422, "invalid", where)
    o = db.get(Order, x.order_id)
    if o is None or o.kind not in kinds or o.status in ("cancelled", "declined"):
        raise problem(422, "invalid", where)
    return x
