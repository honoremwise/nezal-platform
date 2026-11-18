"""Stock rules: quantities on hand come from the movement history; nothing goes below zero.

Quantities leaving a branch are taken from batches with the earliest expiry first (FEFO), unless
a batch is named. Each (branch, product) is locked while it changes, so two cashiers or stock
keepers can never both take the last item.
"""

import uuid
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .models import WHOLE_UNITS, Lot, Product, StockMovement


class StockProblem(Exception):
    def __init__(self, code: str, field: str | None = None):
        super().__init__(code)
        self.code = code
        self.field = field


@dataclass
class Take:
    lot_id: uuid.UUID | None
    quantity: Decimal


def lock(db: Session, branch_id: uuid.UUID, product_id: uuid.UUID) -> None:
    """Hold this branch's stock of this product until the transaction ends."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
               {"key": f"stock:{branch_id}:{product_id}"})


def on_hand(db: Session, branch_id: uuid.UUID, product_id: uuid.UUID) -> dict[uuid.UUID | None, Decimal]:
    """Quantity per batch (None = no batch) at this branch."""
    rows = db.execute(
        select(StockMovement.lot_id, func.sum(StockMovement.quantity))
        .where(StockMovement.branch_id == branch_id, StockMovement.product_id == product_id)
        .group_by(StockMovement.lot_id)
    ).all()
    return {lot_id: total for lot_id, total in rows if total}


def check_quantity(product: Product, quantity: Decimal, field: str = "quantity") -> None:
    if product.unit in WHOLE_UNITS and quantity != quantity.to_integral_value():
        raise StockProblem("whole_numbers_only", field)


def allocate(db: Session, product: Product, branch_id: uuid.UUID, quantity: Decimal,
             lot_id: uuid.UUID | None = None) -> list[Take]:
    """Which batches to take `quantity` from. Raises not_enough_stock. Call lock() first."""
    stock = on_hand(db, branch_id, product.id)
    if not product.tracks_lots:
        if lot_id is not None:
            raise StockProblem("no_batches", "lot_id")
        if sum(stock.values(), Decimal(0)) < quantity:
            raise StockProblem("not_enough_stock", "quantity")
        return [Take(None, quantity)]

    if lot_id is not None:
        if stock.get(lot_id, Decimal(0)) < quantity:
            raise StockProblem("not_enough_stock", "quantity")
        return [Take(lot_id, quantity)]

    lots = {lot.id: lot for lot in db.scalars(select(Lot).where(Lot.id.in_([k for k in stock if k])))}
    order = sorted(
        (k for k, v in stock.items() if k is not None and v > 0),
        key=lambda k: (lots[k].expires_on is None, lots[k].expires_on or 0, lots[k].code),
    )
    takes, left = [], quantity
    for k in order:
        part = min(stock[k], left)
        takes.append(Take(k, part))
        left -= part
        if left == 0:
            return takes
    raise StockProblem("not_enough_stock", "quantity")


def show(quantity: Decimal | None) -> str:
    """12.500 -> "12.5", 100 -> "100"."""
    value = (quantity or Decimal(0)).normalize()
    return format(value, "f")
