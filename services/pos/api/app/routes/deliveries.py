"""/api/riders and /api/deliveries: who takes sales to customers, and where each delivery stands.

Steps: waiting -> on the way (a rider is needed) -> delivered, or failed (with a reason).
A failed delivery can be tried again (back to waiting). Every step is kept with who made it.
Cashiers can dispatch and update deliveries; owners and administrators manage riders.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import Delivery, DeliveryEvent, Rider, Sale, utcnow
from .api import _clean, problem, tenant_db

router = APIRouter(prefix="/api")

NEXT = {
    "waiting": {"on_the_way", "failed"},
    "on_the_way": {"delivered", "failed"},
    "failed": {"waiting"},
    "delivered": set(),
}


# ---------- riders ----------

class RiderIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _rider(r: Rider) -> dict:
    return {"id": str(r.id), "name": r.name, "phone": r.phone, "is_active": r.is_active}


def _rider_taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(Rider.id).where(Rider.org_id == person.org_id, func.lower(Rider.name) == name.lower())
    if exclude is not None:
        query = query.where(Rider.id != exclude)
    return db.scalar(query) is not None


@router.get("/riders")
def list_riders(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [_rider(r) for r in db.scalars(select(Rider).where(Rider.org_id == person.org_id).order_by(Rider.name))]


@router.post("/riders", status_code=201)
def create_rider(data: RiderIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _rider_taken(db, person, data.name):
        raise problem(409, "name_taken", "name")
    rider = Rider(org_id=person.org_id, name=data.name, phone=_clean(data.phone), is_active=data.is_active)
    db.add(rider)
    db.commit()
    return _rider(rider)


@router.patch("/riders/{rider_id}")
def update_rider(rider_id: uuid.UUID, data: RiderIn, person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    rider = db.scalar(select(Rider).where(Rider.id == rider_id, Rider.org_id == person.org_id))
    if rider is None:
        raise problem(404, "not_found")
    if _rider_taken(db, person, data.name, exclude=rider.id):
        raise problem(409, "name_taken", "name")
    rider.name, rider.phone, rider.is_active = data.name, _clean(data.phone), data.is_active
    db.commit()
    return _rider(rider)


# ---------- deliveries ----------

def start_delivery(db: Session, person: Person, sale: Sale) -> Delivery:
    """Called when a sale with a delivery is made."""
    delivery = Delivery(org_id=person.org_id, sale_id=sale.id, branch_id=sale.branch_id, status="waiting",
                        address=sale.delivery_address)
    delivery.events.append(DeliveryEvent(org_id=person.org_id, status="waiting",
                                         user_name=person.name[:120] or person.email[:120]))
    db.add(delivery)
    return delivery


def delivery_out(d: Delivery, full: bool = True) -> dict:
    s = d.sale
    data = {
        "id": str(d.id), "sale_id": str(s.id), "number": s.number, "status": d.status,
        "branch": s.branch.name, "customer_name": s.customer_name, "customer_phone": s.customer_phone,
        "address": d.address, "fee": s.delivery_fee, "total": s.total, "note": d.note,
        "rider_id": str(d.rider_id) if d.rider_id else None, "rider": d.rider.name if d.rider else None,
        "rider_phone": d.rider.phone if d.rider else None,
        "created_at": d.created_at.isoformat(), "out_at": d.out_at.isoformat() if d.out_at else None,
        "done_at": d.done_at.isoformat() if d.done_at else None,
        "items": sum(1 for _ in s.lines),
    }
    if full:
        data["events"] = [{"status": e.status, "rider": e.rider_name, "note": e.note, "user_name": e.user_name,
                           "at": e.created_at.isoformat()} for e in d.events]
    return data


@router.get("/deliveries")
def list_deliveries(status: str = "open", branch_id: uuid.UUID | None = None,
                    person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(Delivery).where(Delivery.org_id == person.org_id)
    if status == "open":
        query = query.where(Delivery.status.in_(("waiting", "on_the_way", "failed")))
    elif status in NEXT:
        query = query.where(Delivery.status == status)
    if branch_id is not None:
        query = query.where(Delivery.branch_id == branch_id)
    rows = db.scalars(query.order_by(Delivery.created_at.desc()).limit(300)).all()
    return [delivery_out(d) for d in rows]


class DeliveryUpdate(BaseModel):
    status: Literal["waiting", "on_the_way", "delivered", "failed"] | None = None
    rider_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=300)


@router.post("/deliveries/{delivery_id}")
def update_delivery(delivery_id: uuid.UUID, data: DeliveryUpdate, person: Person = Depends(current_person),
                    db: Session = Depends(tenant_db)):
    d = db.scalar(select(Delivery).where(Delivery.id == delivery_id, Delivery.org_id == person.org_id)
                  .with_for_update())
    if d is None:
        raise problem(404, "not_found")
    if data.rider_id is not None:
        if d.status not in ("waiting", "on_the_way"):
            raise problem(409, "delivery_finished")
        rider = db.scalar(select(Rider).where(Rider.id == data.rider_id, Rider.org_id == person.org_id))
        if rider is None:
            raise problem(404, "not_found", "rider_id")
        if not rider.is_active:
            raise problem(409, "rider_inactive", "rider_id")
        d.rider_id, d.rider = rider.id, rider
    status = data.status or d.status
    if data.status and data.status != d.status:
        if data.status not in NEXT[d.status]:
            raise problem(409, "bad_step", "status")
        if data.status == "on_the_way" and d.rider_id is None:
            raise problem(422, "rider_required", "rider_id")
        if data.status == "failed" and not (data.note or "").strip():
            raise problem(422, "reason_required", "note")
        now = utcnow()
        if data.status == "on_the_way":
            d.out_at = now
        if data.status in ("delivered", "failed"):
            d.done_at = now
        if data.status == "waiting":
            d.out_at = d.done_at = None
        d.status = data.status
    if data.note is not None:
        d.note = _clean(data.note)
    d.events.append(DeliveryEvent(org_id=person.org_id, status=status, rider_name=d.rider.name if d.rider else None,
                                  note=_clean(data.note), user_name=person.name[:120] or person.email[:120]))
    db.commit()
    db.refresh(d)
    return delivery_out(d)
