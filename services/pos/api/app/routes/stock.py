"""/api/stock: what is on hand, the history, and the four stock actions.

Every action sends an id made by the screen. Sending the same action again (a double click,
a retried request) returns the first result instead of recording it twice.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import ADJUST_REASONS, Branch, Lot, Product, ProductShelf, StockMovement, StockOperation, utcnow
from ..stock import StockProblem, Take, allocate, check_quantity, lock, on_hand, show
from ..pricing import today
from .api import problem, tenant_db

router = APIRouter(prefix="/api/stock")

Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
SignedQuantity = Annotated[Decimal, Field(max_digits=14, decimal_places=3)]
Note = Annotated[str | None, Field(default=None, max_length=300)]


# ---------- reading ----------

@router.get("")
def stock_on_hand(
    branch_id: uuid.UUID | None = None, q: str = "", only_in_stock: bool = False,
    person: Person = Depends(current_person), db: Session = Depends(tenant_db),
):
    """Every product with its quantity (at one branch, or all branches) and its batches."""
    sums = select(StockMovement.product_id, StockMovement.lot_id, func.sum(StockMovement.quantity)).where(
        StockMovement.org_id == person.org_id
    )
    if branch_id is not None:
        _branch(db, person, branch_id)
        sums = sums.where(StockMovement.branch_id == branch_id)
    per_lot: dict[uuid.UUID, dict] = {}
    for product_id, lot_id, total in db.execute(sums.group_by(StockMovement.product_id, StockMovement.lot_id)):
        if total:
            per_lot.setdefault(product_id, {})[lot_id] = total

    lot_ids = [k for lots in per_lot.values() for k in lots if k]
    lots = {lot.id: lot for lot in db.scalars(select(Lot).where(Lot.id.in_(lot_ids)))} if lot_ids else {}
    query = select(Product).where(Product.org_id == person.org_id)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(func.lower(Product.name).like(like) | func.lower(Product.sku).like(like)
                            | (Product.barcode == q.strip()))
    shelves = {}
    if branch_id is not None:
        shelves = dict(db.execute(select(ProductShelf.product_id, ProductShelf.shelf)
                                  .where(ProductShelf.branch_id == branch_id)).all())
    rows = []
    for product in db.scalars(query.order_by(Product.name).limit(1000)):
        totals = per_lot.get(product.id, {})
        quantity = sum(totals.values(), Decimal(0))
        if only_in_stock and quantity <= 0:
            continue
        if not product.is_active and quantity == 0:
            continue
        batches = sorted(
            ({"id": str(k), "code": lots[k].code, "expires_on": lots[k].expires_on, "quantity": show(v)}
             for k, v in totals.items() if k and v),
            key=lambda b: (b["expires_on"] is None, b["expires_on"] or date.max, b["code"]),
        )
        rows.append({
            "product_id": str(product.id), "name": product.name, "sku": product.sku, "unit": product.unit,
            "tracks_lots": product.tracks_lots, "is_active": product.is_active, "quantity": show(quantity),
            "batches": batches, "next_expiry": batches[0]["expires_on"] if batches else None,
            "shelf": shelves.get(product.id),
        })
    return rows


@router.get("/history")
def history(
    branch_id: uuid.UUID | None = None, product_id: uuid.UUID | None = None,
    limit: int = Query(200, ge=1, le=1000), person: Person = Depends(current_person),
    db: Session = Depends(tenant_db),
):
    query = (select(StockMovement).join(StockOperation)
             .where(StockMovement.org_id == person.org_id)
             .order_by(StockMovement.created_at.desc(), StockMovement.position))
    if branch_id is not None:
        query = query.where(StockMovement.branch_id == branch_id)
    if product_id is not None:
        query = query.where(StockMovement.product_id == product_id)
    return [_movement(m) for m in db.scalars(query.limit(limit))]


def _movement(m: StockMovement) -> dict:
    op = m.operation
    kind = op.kind
    if kind == "transfer":
        kind = "transfer_out" if m.quantity < 0 else "transfer_in"
    return {
        "id": str(m.id), "operation_id": str(op.id), "at": m.created_at.isoformat(), "kind": kind,
        "reason": op.reason, "note": op.note, "user_name": op.user_name,
        "branch_id": str(m.branch_id), "branch": m.branch.name,
        "product_id": str(m.product_id), "product": m.product.name, "sku": m.product.sku, "unit": m.product.unit,
        "lot": m.lot.code if m.lot else None, "expires_on": m.lot.expires_on if m.lot else None,
        "quantity": show(m.quantity),
    }


def _operation(op: StockOperation) -> dict:
    return {
        "id": str(op.id), "kind": op.kind, "branch": op.branch.name,
        "to_branch": op.to_branch.name if op.to_branch else None, "reason": op.reason, "note": op.note,
        "user_name": op.user_name, "at": op.created_at.isoformat(),
        "lines": [_movement(m) for m in op.movements],
    }


# ---------- helpers ----------

def _branch(db: Session, person: Person, branch_id: uuid.UUID, active: bool = False) -> Branch:
    branch = db.scalar(select(Branch).where(Branch.id == branch_id, Branch.org_id == person.org_id))
    if branch is None:
        raise problem(404, "not_found", "branch_id")
    if active and not branch.is_active:
        raise problem(409, "branch_inactive", "branch_id")
    return branch


def _product(db: Session, person: Person, product_id: uuid.UUID) -> Product:
    product = db.scalar(select(Product).where(Product.id == product_id, Product.org_id == person.org_id))
    if product is None:
        raise problem(404, "not_found", "product_id")
    return product


def _lot(db: Session, person: Person, product: Product, lot_id: uuid.UUID | None) -> uuid.UUID | None:
    if lot_id is None:
        return None
    lot = db.scalar(select(Lot).where(Lot.id == lot_id, Lot.org_id == person.org_id, Lot.product_id == product.id))
    if lot is None:
        raise problem(404, "not_found", "lot_id")
    return lot.id


def _already_done(db: Session, person: Person, operation_id: uuid.UUID, response: Response) -> dict | None:
    op = db.scalar(select(StockOperation).where(StockOperation.id == operation_id,
                                                StockOperation.org_id == person.org_id))
    if op is None:
        return None
    response.status_code = 200
    return _operation(op)


def _start(person: Person, operation_id: uuid.UUID, kind: str, branch_id: uuid.UUID, **extra) -> StockOperation:
    return StockOperation(id=operation_id, org_id=person.org_id, kind=kind, branch_id=branch_id,
                          user_id=person.user_id, user_name=person.name[:120] or person.email[:120], **extra)


def _add(op: StockOperation, person: Person, branch_id, product_id, lot_id, quantity: Decimal) -> None:
    op.movements.append(StockMovement(org_id=person.org_id, branch_id=branch_id, product_id=product_id,
                                      lot_id=lot_id, quantity=quantity, position=len(op.movements)))


def _flush(db: Session) -> None:
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise problem(409, "duplicate_operation")


def _finish(db: Session, op: StockOperation) -> dict:
    db.add(op)
    try:
        db.commit()
    except IntegrityError:
        # The same action arrived twice at the same moment: the first one won.
        db.rollback()
        raise problem(409, "duplicate_operation")
    db.refresh(op)
    return _operation(op)


def _stock_problem(err: StockProblem, prefix: str = ""):
    return problem(409 if err.code == "not_enough_stock" else 422, err.code, prefix + (err.field or ""))


# ---------- receive (also used for opening stock) ----------

def receive_line(db: Session, person: Person, op: StockOperation, product: Product, quantity: Decimal,
                 lot_code: str | None, expires_on: date | None, field: str = "") -> None:
    """Add one received line to op: checks the quantity, finds or creates the batch."""
    try:
        check_quantity(product, quantity)
    except StockProblem as err:
        raise _stock_problem(err, field)
    lot_id = None
    if product.tracks_lots:
        code = (lot_code or "").strip()
        if not code:
            raise problem(422, "lot_required", f"{field}lot_code")
        lot = db.scalar(select(Lot).where(Lot.org_id == person.org_id, Lot.product_id == product.id, Lot.code == code))
        if lot is None:
            if expires_on is not None and expires_on < today():
                raise problem(422, "already_expired", f"{field}expires_on")  # write it off instead of receiving it
            lot = Lot(org_id=person.org_id, product_id=product.id, code=code, expires_on=expires_on)
            db.add(lot)
            db.flush()
        elif lot.expires_on is None and expires_on is not None:
            lot.expires_on = expires_on
        if lot.expires_on is None:  # without it, expired goods could not be kept off the till
            raise problem(422, "expiry_required", f"{field}expires_on")
        lot_id = lot.id
    _add(op, person, op.branch_id, product.id, lot_id, quantity)


class ReceiveLine(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity
    lot_code: str | None = Field(default=None, max_length=60)
    expires_on: date | None = None


class ReceiveIn(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    lines: list[ReceiveLine] = Field(min_length=1, max_length=200)
    note: Note = None


@router.post("/receive", status_code=201)
def receive(data: ReceiveIn, response: Response, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if (done := _already_done(db, person, data.id, response)) is not None:
        return done
    _branch(db, person, data.branch_id, active=True)
    op = _start(person, data.id, "receive", data.branch_id, note=(data.note or "").strip() or None)
    for i, line in enumerate(data.lines):
        product = _product(db, person, line.product_id)
        receive_line(db, person, op, product, line.quantity, line.lot_code, line.expires_on, f"lines.{i}.")
    response.status_code = 201
    return _finish(db, op)


# ---------- adjust ----------

class AdjustIn(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    product_id: uuid.UUID
    lot_id: uuid.UUID | None = None
    quantity: SignedQuantity  # + found, - damaged, lost, expired...
    reason: Literal["damaged", "expired", "lost", "found", "correction", "other"]
    note: Note = None


@router.post("/adjust", status_code=201)
def adjust(data: AdjustIn, response: Response, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if (done := _already_done(db, person, data.id, response)) is not None:
        return done
    if data.quantity == 0:
        raise problem(422, "quantity_zero", "quantity")
    _branch(db, person, data.branch_id)
    product = _product(db, person, data.product_id)
    lot_id = _lot(db, person, product, data.lot_id)
    op = _start(person, data.id, "adjust", data.branch_id, reason=data.reason,
                note=(data.note or "").strip() or None)
    try:
        check_quantity(product, abs(data.quantity))
        if data.quantity > 0:
            if product.tracks_lots and lot_id is None:
                raise StockProblem("lot_required", "lot_id")
            if not product.tracks_lots and lot_id is not None:
                raise StockProblem("no_batches", "lot_id")
            takes = [Take(lot_id, -data.quantity)]
        else:
            lock(db, data.branch_id, product.id)
            takes = allocate(db, product, data.branch_id, -data.quantity, lot_id)
    except StockProblem as err:
        raise _stock_problem(err)
    for take in takes:
        _add(op, person, data.branch_id, product.id, take.lot_id, -take.quantity)
    response.status_code = 201
    return _finish(db, op)


# ---------- transfer between branches ----------

class TransferLine(BaseModel):
    product_id: uuid.UUID
    quantity: Quantity
    lot_id: uuid.UUID | None = None


class TransferIn(BaseModel):
    id: uuid.UUID
    from_branch_id: uuid.UUID
    to_branch_id: uuid.UUID
    lines: list[TransferLine] = Field(min_length=1, max_length=200)
    note: Note = None


@router.post("/transfer", status_code=201)
def transfer(data: TransferIn, response: Response, person: Person = Depends(manager),
             db: Session = Depends(tenant_db)):
    if (done := _already_done(db, person, data.id, response)) is not None:
        return done
    if data.from_branch_id == data.to_branch_id:
        raise problem(422, "same_branch", "to_branch_id")
    _branch(db, person, data.from_branch_id)
    _branch(db, person, data.to_branch_id, active=True)
    op = _start(person, data.id, "transfer", data.from_branch_id, to_branch_id=data.to_branch_id,
                note=(data.note or "").strip() or None)
    # Lock in a fixed order so two transfers can never wait on each other forever.
    lines = [(_product(db, person, line.product_id), line) for line in data.lines]
    for product_id in sorted({p.id for p, _ in lines}, key=str):
        lock(db, data.from_branch_id, product_id)
    db.add(op)
    for i, (product, line) in enumerate(lines):
        lot_id = _lot(db, person, product, line.lot_id)
        try:
            check_quantity(product, line.quantity)
            # Earlier lines are already written (flushed), so the same product twice is counted right.
            takes = allocate(db, product, data.from_branch_id, line.quantity, lot_id)
        except StockProblem as err:
            raise _stock_problem(err, f"lines.{i}.")
        for take in takes:
            _add(op, person, data.from_branch_id, product.id, take.lot_id, -take.quantity)
            _add(op, person, data.to_branch_id, product.id, take.lot_id, take.quantity)
        _flush(db)
    response.status_code = 201
    return _finish(db, op)


# ---------- count ----------

class CountIn(BaseModel):
    id: uuid.UUID
    branch_id: uuid.UUID
    product_id: uuid.UUID
    lot_id: uuid.UUID | None = None
    counted: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=3)]
    note: Note = None
    counted_at: datetime | None = None  # counted on a device without internet and sent later: when it was counted


OFFLINE_COUNT_DAYS = 3


@router.post("/count", status_code=201)
def count(data: CountIn, response: Response, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Record what is really on the shelf; the difference becomes a history line."""
    if (done := _already_done(db, person, data.id, response)) is not None:
        return done
    _branch(db, person, data.branch_id)
    product = _product(db, person, data.product_id)
    lot_id = _lot(db, person, product, data.lot_id)
    if product.tracks_lots and lot_id is None:
        raise problem(422, "lot_required", "lot_id")
    if not product.tracks_lots and lot_id is not None:
        raise problem(422, "no_batches", "lot_id")
    try:
        check_quantity(product, data.counted, "counted")
    except StockProblem as err:
        raise _stock_problem(err)
    lock(db, data.branch_id, product.id)
    stock = on_hand(db, data.branch_id, product.id)
    expected = stock.get(lot_id, Decimal(0)) if product.tracks_lots else sum(stock.values(), Decimal(0))
    when = {}
    if data.counted_at is not None:
        # Counted offline: what the shelf should have held then, so sales and receipts recorded since still count.
        at = data.counted_at if data.counted_at.tzinfo else data.counted_at.replace(tzinfo=timezone.utc)
        if at > utcnow() + timedelta(minutes=5):
            raise problem(422, "invalid", "counted_at")
        if at < utcnow() - timedelta(days=OFFLINE_COUNT_DAYS):
            raise problem(422, "count_too_old", "counted_at")
        since = select(func.coalesce(func.sum(StockMovement.quantity), 0)).join(StockOperation, StockOperation.id == StockMovement.operation_id).where(
            StockMovement.branch_id == data.branch_id, StockMovement.product_id == product.id, StockOperation.created_at > at)
        if product.tracks_lots:
            since = since.where(StockMovement.lot_id == lot_id)
        expected -= Decimal(db.scalar(since) or 0)
        when = {"created_at": min(at, utcnow())}
    op = _start(person, data.id, "count", data.branch_id, note=(data.note or "").strip() or None, **when)
    difference = data.counted - expected
    if difference == 0 and data.counted_at is not None:
        # Counted offline and the shelf matched: nothing to record.
        return {"id": str(data.id), "kind": "count", "unchanged": True, "expected": show(expected), "counted": show(data.counted)}
    if difference == 0:
        raise problem(409, "count_matches", "counted")
    _add(op, person, data.branch_id, product.id, lot_id, difference)
    response.status_code = 201
    return {**_finish(db, op), "expected": show(expected), "counted": show(data.counted)}



@router.get("/alerts")
def alerts(branch_id: uuid.UUID, days: int = Query(60, ge=1, le=365), person: Person = Depends(current_person),
           db: Session = Depends(tenant_db)):
    """Running low (at or below the reorder level) and batches expiring within `days` (or expired)."""
    from ..pricing import today as local_today

    _branch(db, person, branch_id)
    totals = dict(db.execute(
        select(StockMovement.product_id, func.sum(StockMovement.quantity))
        .where(StockMovement.org_id == person.org_id, StockMovement.branch_id == branch_id)
        .group_by(StockMovement.product_id)
    ).all())
    low = []
    for product in db.scalars(select(Product).where(Product.org_id == person.org_id, Product.is_active.is_(True),
                                                    Product.reorder_level.is_not(None)).order_by(Product.name)):
        quantity = totals.get(product.id, Decimal(0))
        if quantity <= product.reorder_level:
            low.append({"product_id": str(product.id), "name": product.name, "sku": product.sku, "unit": product.unit,
                        "quantity": show(quantity), "reorder_level": show(product.reorder_level)})
    on = local_today()
    limit = on + timedelta(days=days)
    batches = db.execute(
        select(Lot, func.sum(StockMovement.quantity)).join(StockMovement, StockMovement.lot_id == Lot.id)
        .where(Lot.org_id == person.org_id, StockMovement.branch_id == branch_id, Lot.expires_on.is_not(None),
               Lot.expires_on <= limit)
        .group_by(Lot.id).having(func.sum(StockMovement.quantity) > 0).order_by(Lot.expires_on)
    ).all()
    names = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_([lot.product_id for lot, _ in batches])))} if batches else {}
    expiring = [{"product_id": str(lot.product_id), "name": names[lot.product_id].name, "sku": names[lot.product_id].sku,
                 "batch": lot.code, "expires_on": lot.expires_on, "days_left": (lot.expires_on - on).days,
                 "quantity": show(qty), "expired": lot.expires_on < on} for lot, qty in batches]
    return {"low": low, "expiring": expiring, "days": days}
