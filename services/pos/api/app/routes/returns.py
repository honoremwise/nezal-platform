"""/api/returns: giving back part or all of a receipt (a credit note) and refunding it.

- The receipt itself never changes; the credit note points to it.
- A cashier's return waits for an owner's or administrator's approval (a second person);
  an owner's or administrator's return is approved at once, under their name.
- On approval: goods go back on the shelf (unless marked damaged), into the same batches they
  left from, and a cash refund comes out of a till open at that branch: the cashier's who asked for it
  (they hand the money over), else the approver's, else any open till there.
- Nothing can be returned twice: pending and approved returns count against what was sold.
"""

import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import (
    Business,
    CreditNote,
    CreditNoteLine,
    RecipeLine,
    Sale,
    SaleLine,
    Shift,
    StockMovement,
    StockOperation,
    utcnow,
)
from ..pricing import whole
from ..stock import StockProblem, check_quantity, show
from .api import _clean, problem, tenant_db

router = APIRouter(prefix="/api")

Quantity = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]


def _returned(db: Session, sale_id: uuid.UUID, exclude: uuid.UUID | None = None) -> dict:
    """Quantity already returned (approved or waiting) per sale line."""
    query = (select(CreditNoteLine.sale_line_id, func.sum(CreditNoteLine.quantity))
             .join(CreditNote, CreditNote.id == CreditNoteLine.credit_note_id)
             .where(CreditNote.sale_id == sale_id, CreditNote.status.in_(("pending", "approved"))))
    if exclude is not None:
        query = query.where(CreditNote.id != exclude)
    return dict(db.execute(query.group_by(CreditNoteLine.sale_line_id)).all())


def _get_sale(db: Session, person: Person, sale_id: uuid.UUID) -> Sale:
    sale = db.scalar(select(Sale).where(Sale.id == sale_id, Sale.org_id == person.org_id))
    if sale is None:
        raise problem(404, "not_found", "sale_id")
    return sale


@router.get("/sales/{sale_id}/returnable")
def returnable(sale_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    sale = _get_sale(db, person, sale_id)
    back = _returned(db, sale.id)
    return [{
        "sale_line_id": str(l.id), "product_id": str(l.product_id), "name": l.name, "unit": l.unit,
        "sold": show(l.quantity), "returned": show(back.get(l.id, Decimal(0))),
        "remaining": show(l.quantity - back.get(l.id, Decimal(0))),
        "unit_refund": whole(Decimal(l.total) / l.quantity),
    } for l in sale.lines]


def credit_note_out(cn: CreditNote) -> dict:
    return {
        "id": str(cn.id), "number": cn.number, "status": cn.status, "sale_id": str(cn.sale_id),
        "sale_number": cn.sale.number, "branch": cn.branch.name, "reason": cn.reason, "restock": cn.restock,
        "refund_method": cn.refund_method, "refund_reference": cn.refund_reference, "total": cn.total, "vat": cn.vat,
        "requested_by": cn.requested_by_name, "decided_by": cn.decided_by_name,
        "decided_at": cn.decided_at.isoformat() if cn.decided_at else None, "decision_note": cn.decision_note,
        "created_at": cn.created_at.isoformat(),
        "lines": [{"name": l.name, "quantity": show(l.quantity), "amount": l.amount, "vat": l.vat} for l in cn.lines],
    }


def _approve(db: Session, person: Person, cn: CreditNote) -> None:
    """Refund and (if asked) put the goods back, under the approver's name."""
    cn.status, cn.decided_at = "approved", utcnow()
    cn.decided_by_id, cn.decided_by_name = person.user_id, person.name[:120] or person.email[:120]
    if cn.refund_method == "cash":
        open_here = (select(Shift).where(Shift.org_id == person.org_id, Shift.branch_id == cn.branch_id,
                                         Shift.closed_at.is_(None)))
        shift = (db.scalar(open_here.where(Shift.user_id == cn.requested_by_id))
                 or db.scalar(open_here.where(Shift.user_id == person.user_id))
                 or db.scalar(open_here.order_by(Shift.opened_at.desc()).limit(1)))
        if shift is None:
            raise problem(409, "no_open_shift_here")
        cn.shift_id = shift.id
    if not cn.restock:
        return
    # Back into the batches the goods left from, the last-taken batch first.
    sale_op = db.scalar(select(StockOperation).where(StockOperation.sale_id == cn.sale_id))
    op = StockOperation(id=uuid.uuid4(), org_id=person.org_id, kind="return", branch_id=cn.branch_id,
                        credit_note_id=cn.id, user_id=person.user_id, user_name=cn.decided_by_name,
                        note=f"{cn.number}: {cn.reason}"[:300])
    for line in cn.lines:
        left = line.quantity
        taken = [m for m in (sale_op.movements if sale_op else []) if m.product_id == line.product_id]
        for m in reversed(taken):
            if left <= 0:
                break
            part = min(-m.quantity, left)
            op.movements.append(StockMovement(org_id=person.org_id, branch_id=cn.branch_id, product_id=line.product_id,
                                              lot_id=m.lot_id, quantity=part, position=len(op.movements)))
            left -= part
        if left > 0 and not db.scalar(select(RecipeLine.id).where(RecipeLine.product_id == line.product_id).limit(1)):
            # (a dish's ingredients are not put back)
            op.movements.append(StockMovement(org_id=person.org_id, branch_id=cn.branch_id, product_id=line.product_id,
                                              lot_id=None, quantity=left, position=len(op.movements)))
    db.add(op)


class ReturnLineIn(BaseModel):
    sale_line_id: uuid.UUID
    quantity: Quantity


class ReturnIn(BaseModel):
    id: uuid.UUID  # made by the screen: sending twice records it once
    sale_id: uuid.UUID
    lines: list[ReturnLineIn] = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=200)
    restock: bool = True
    refund_method: Literal["cash", "momo", "card", "account"] = "cash"  # account: off what the customer owes
    refund_reference: str | None = Field(default=None, max_length=60)


@router.post("/returns", status_code=201)
def create_return(data: ReturnIn, response: Response, person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    existing = db.scalar(select(CreditNote).where(CreditNote.id == data.id, CreditNote.org_id == person.org_id))
    if existing is not None:
        response.status_code = 200
        return credit_note_out(existing)
    if not data.reason.strip():
        raise problem(422, "reason_required", "reason")
    sale = _get_sale(db, person, data.sale_id)
    if sale.insurer_id is not None:
        raise problem(409, "insured_sale")  # the insurer's share is settled through the claim, not a refund
    if data.refund_method == "account" and sale.customer_id is None:
        raise problem(422, "customer_required", "refund_method")
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"returns:{sale.id}"})
    lines = {l.id: l for l in sale.lines}
    back = _returned(db, sale.id)
    business = db.get(Business, person.org_id)
    cn_lines, total, vat = [], 0, 0
    for i, item in enumerate(data.lines):
        line: SaleLine | None = lines.get(item.sale_line_id)
        if line is None:
            raise problem(404, "not_found", f"lines.{i}.sale_line_id")
        if item.quantity + back.get(line.id, Decimal(0)) > line.quantity:
            raise problem(409, "more_than_sold", f"lines.{i}.quantity")
        if line.unit in ("piece", "box", "pack", "bottle", "service") and item.quantity != item.quantity.to_integral_value():
            raise problem(422, "whole_numbers_only", f"lines.{i}.quantity")
        back[line.id] = back.get(line.id, Decimal(0)) + item.quantity
        # The share of what the customer really paid for this line (after discounts).
        amount = whole(Decimal(line.total) * item.quantity / line.quantity)
        line_vat = whole(Decimal(line.vat) * item.quantity / line.quantity)
        cn_lines.append(CreditNoteLine(org_id=person.org_id, sale_line_id=line.id, product_id=line.product_id,
                                       name=line.name, quantity=item.quantity, amount=amount, vat=line_vat,
                                       unit_cost=line.unit_cost))
        total += amount
        vat += line_vat
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"cn-number:{person.org_id}"})
    seq = (db.scalar(select(func.max(CreditNote.seq)).where(CreditNote.org_id == person.org_id)) or 0) + 1
    cn = CreditNote(id=data.id, org_id=person.org_id, seq=seq, sale_id=sale.id, branch_id=sale.branch_id,
                    status="pending", reason=data.reason.strip(), restock=data.restock,
                    refund_method=data.refund_method, refund_reference=_clean(data.refund_reference),
                    total=total, vat=vat, requested_by_id=person.user_id,
                    requested_by_name=person.name[:120] or person.email[:120])
    cn.lines = cn_lines
    db.add(cn)
    db.flush()
    if person.can_manage:
        _approve(db, person, cn)
    db.commit()
    db.refresh(cn)
    return credit_note_out(cn)


@router.get("/returns")
def list_returns(status: str = "pending", person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(CreditNote).where(CreditNote.org_id == person.org_id)
    if status in ("pending", "approved", "rejected"):
        query = query.where(CreditNote.status == status)
    return [credit_note_out(cn) for cn in db.scalars(query.order_by(CreditNote.seq.desc()).limit(300))]


def _pending(db: Session, person: Person, cn_id: uuid.UUID) -> CreditNote:
    cn = db.scalar(select(CreditNote).where(CreditNote.id == cn_id, CreditNote.org_id == person.org_id)
                   .with_for_update())
    if cn is None:
        raise problem(404, "not_found")
    if cn.status != "pending":
        raise problem(409, "already_decided")
    if cn.requested_by_id == person.user_id:
        raise problem(403, "second_person_needed")
    return cn


class DecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=200)


@router.post("/returns/{cn_id}/approve")
def approve_return(cn_id: uuid.UUID, data: DecisionIn, person: Person = Depends(manager),
                   db: Session = Depends(tenant_db)):
    cn = _pending(db, person, cn_id)
    cn.decision_note = _clean(data.note)
    _approve(db, person, cn)
    db.commit()
    db.refresh(cn)
    return credit_note_out(cn)


@router.post("/returns/{cn_id}/reject")
def reject_return(cn_id: uuid.UUID, data: DecisionIn, person: Person = Depends(manager),
                  db: Session = Depends(tenant_db)):
    cn = _pending(db, person, cn_id)
    cn.status, cn.decided_at, cn.decision_note = "rejected", utcnow(), _clean(data.note)
    cn.decided_by_id, cn.decided_by_name = person.user_id, person.name[:120] or person.email[:120]
    db.commit()
    db.refresh(cn)
    return credit_note_out(cn)
