"""Stock kept in the books, at average cost.

A product that tracks stock has a quantity on hand and what that quantity cost in all (stock_value); its average cost is
the one divided by the other. Goods in (received for a purchase order, bought on a bill, counted in) add their cost;
goods out (sold on an invoice, counted out) take the average cost, which goes to cost of goods sold. Every movement is a
StockMove, and the Stock account in the books always equals the value of all products: each movement posts the same
amount.

Purchase orders: goods received are posted at the order's price (stock up, "goods received, not billed" up); the bill
then clears "goods received, not billed", and any difference between the bill's price and the order's goes to stock.
"""

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Account, Item, Order, OrderLine, StockMove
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


def move(db: Session, item: Item, day: date, kind: str, quantity: Decimal, value: int, who: str,
         source_id: uuid.UUID | None = None, note: str | None = None) -> StockMove:
    """Quantity and value in (positive) or out (negative). Never below zero."""
    quantity = Decimal(quantity).quantize(Q)
    on_hand = Decimal(item.on_hand) + quantity
    if on_hand < 0:
        raise problem(409, "not_enough_stock", item=item.name, on_hand=float(item.on_hand))
    item.on_hand = on_hand
    item.stock_value = item.stock_value + value
    if on_hand == 0:
        item.stock_value = 0 if abs(item.stock_value) <= 1 else item.stock_value  # rounding left over when all is gone
    m = StockMove(org_id=item.org_id, item_id=item.id, date=day, kind=kind, quantity=quantity, value=value, source_id=source_id,
                  note=(note or None) and note[:300], created_by=who[:120])
    db.add(m)
    return m


def take_out(db: Session, item: Item, quantity: Decimal, day: date, kind: str, who: str, source_id=None, note=None) -> int:
    """Goods out at average cost (all that is left: all its value). Returns the cost (the movement: db.info["last_stock_move"])."""
    quantity = Decimal(quantity).quantize(Q)
    if quantity > Decimal(item.on_hand):
        raise problem(409, "not_enough_stock", item=item.name, on_hand=float(item.on_hand))
    cost = item.stock_value if quantity == Decimal(item.on_hand) else money(avg_cost(item) * quantity)
    db.info["last_stock_move"] = move(db, item, day, kind, -quantity, -cost, who, source_id, note)
    return cost


def undo(db: Session, source_id: uuid.UUID, day: date, who: str, note: str) -> None:
    """What a voided document did to stock, undone (goods come back, or go out again)."""
    for m in db.scalars(select(StockMove).where(StockMove.source_id == source_id, StockMove.kind != "undo")).all():
        item = db.get(Item, m.item_id, with_for_update=True)
        if item is None:
            continue
        if Decimal(m.quantity) > 0 and Decimal(item.on_hand) < Decimal(m.quantity):
            raise problem(409, "stock_already_used", item=item.name)
        move(db, item, day, "undo", -Decimal(m.quantity), -m.value, who, source_id, note)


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
