"""Admissions and finance offices.

The registrar's office (Campus managers) can do everything. It can also name other staff, by their Nezal email,
to the admissions office (intakes, applications, decisions, enrolment) or the finance office (fee structures,
billing, payments, receipts, students' accounts). They see only their office's pages, not marks or records.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import StaffRole
from .api import clean, problem, tenant_db, who

router = APIRouter(prefix="/api/offices", tags=["offices"])

Office = Literal["admissions", "finance"]


def offices_of(db: Session, person: Person) -> list[str]:
    """The offices this person works in; the registrar's office works in all of them."""
    if person.can_manage:
        return ["admissions", "finance"]
    if not person.email or person.app_role == "student":
        return []
    found = db.scalars(select(StaffRole.office).where(StaffRole.org_id == person.org_id,
                                                      StaffRole.email == person.email.strip().lower()))
    return sorted(set(found))


def _office(name: str):
    def check(person: Person = Depends(current_person), db: Session = Depends(tenant_db)) -> Person:
        if name not in offices_of(db, person):
            raise problem(403, "office_only")
        return person
    return check


admissions_office = _office("admissions")
finance_office = _office("finance")


def any_office(person: Person = Depends(current_person), db: Session = Depends(tenant_db)) -> Person:
    """The registrar's office, admissions or finance: e.g. finding a student to record a payment for."""
    if not offices_of(db, person):
        raise problem(403, "office_only")
    return person


class RoleIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    office: Office


def role_out(r: StaffRole) -> dict:
    return {"id": str(r.id), "email": r.email, "name": r.name, "office": r.office, "added_by": r.user_name,
            "added_at": r.created_at.isoformat()}


@router.get("")
def list_roles(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(StaffRole).where(StaffRole.org_id == person.org_id).order_by(StaffRole.office, StaffRole.name))
    return [role_out(r) for r in rows]


@router.post("", status_code=201)
def add_role(data: RoleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = StaffRole(org_id=person.org_id, email=str(data.email).strip().lower(), name=clean(data.name) or str(data.email), office=data.office,
                  user_name=who(person))
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_exists", "email") from None
    db.refresh(r)
    return role_out(r)


@router.delete("/{role_id}", status_code=204)
def remove_role(role_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = db.get(StaffRole, role_id)
    if r is None or r.org_id != person.org_id:
        raise problem(404, "not_found")
    db.delete(r)
    db.commit()
