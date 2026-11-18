"""/api/held: baskets put aside at the till (the customer went to fetch money) and resumed later.

Anyone working at the branch can resume a held basket; resuming takes it off the list. Prices
are worked out again when it is resumed.
"""

import uuid

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import HeldBasket
from .api import _clean, problem, tenant_db
from .sales import BasketIn, _build
from .stock import _branch

router = APIRouter(prefix="/api/held")


class HoldIn(BasketIn):
    label: str | None = Field(default=None, max_length=120)  # e.g. the customer's name


def held_out(h: HeldBasket) -> dict:
    return {"id": str(h.id), "branch_id": str(h.branch_id), "label": h.label, "user_name": h.user_name,
            "total": h.total, "items": h.items, "created_at": h.created_at.isoformat()}


@router.get("")
def list_held(branch_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _branch(db, person, branch_id)
    rows = db.scalars(select(HeldBasket).where(HeldBasket.org_id == person.org_id, HeldBasket.branch_id == branch_id)
                      .order_by(HeldBasket.created_at)).all()
    return [held_out(h) for h in rows]


@router.post("", status_code=201)
def hold(data: HoldIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    basket, _ = _build(db, person, data, for_sale=False)  # checks products, packs, customer and coupon
    count = db.scalar(select(HeldBasket.id).where(HeldBasket.org_id == person.org_id,
                                                  HeldBasket.branch_id == data.branch_id).offset(49).limit(1))
    if count is not None:
        raise problem(409, "too_many_held")
    held = HeldBasket(org_id=person.org_id, branch_id=data.branch_id, user_id=person.user_id,
                      user_name=person.name[:120] or person.email[:120], label=_clean(data.label),
                      basket=data.model_dump(mode="json", exclude={"label"}), total=basket.total,
                      items=len(basket.lines))
    db.add(held)
    db.commit()
    return held_out(held)


@router.post("/{held_id}/resume")
def resume(held_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The basket as it was held; it is taken off the list (two tills cannot both resume it)."""
    held = db.scalar(select(HeldBasket).where(HeldBasket.id == held_id, HeldBasket.org_id == person.org_id)
                     .with_for_update(skip_locked=True))
    if held is None:
        raise problem(404, "not_found")
    out = {**held_out(held), "basket": held.basket}
    db.delete(held)
    db.commit()
    return out


@router.delete("/{held_id}", status_code=204)
def discard(held_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    held = db.scalar(select(HeldBasket).where(HeldBasket.id == held_id, HeldBasket.org_id == person.org_id))
    if held is None:
        raise problem(404, "not_found")
    db.delete(held)
    db.commit()
