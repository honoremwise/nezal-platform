"""HR roles, the change history and the access log.

Roles are given by email (the person's Nezal sign-in) by an HR admin. The change history and the access log are
for HR admins and auditors; anything about pay is shown only to roles that may see pay.
"""

import uuid
from typing import Literal

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import PAY_ENTITIES
from ..auth import Person, manager
from ..models import AccessLog, ChangeLog, Department, Employee, HrRole
from .api import problem, tenant_db, who

router = APIRouter(prefix="/api")


def _admin_or_auditor(person: Person) -> None:
    if (person.hr_role or person.base_role) not in ("admin", "auditor"):
        raise problem(403, "admins_only")


class RoleIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: Literal["admin", "payroll", "hr", "auditor", "department_head"]
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


def role_out(db: Session, r: HrRole) -> dict:
    person = db.scalar(select(Employee).where(Employee.org_id == r.org_id, Employee.email == r.email))
    names = {str(d.id): d.name for d in db.scalars(select(Department).where(Department.org_id == r.org_id))}
    return {"id": str(r.id), "email": r.email, "role": r.role, "department_ids": r.department_ids or [],
            "departments": [names[d] for d in r.department_ids or [] if d in names],
            "employee": person.full_name if person else None, "user_name": r.user_name}


@router.get("/hr-roles")
def list_roles(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _admin_or_auditor(person)
    return [role_out(db, r) for r in db.scalars(select(HrRole).where(HrRole.org_id == person.org_id).order_by(HrRole.email))]


def _apply(db: Session, person: Person, r: HrRole, data: RoleIn) -> None:
    try:
        email = validate_email(data.email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise problem(422, "invalid_email", "email") from None
    if email == person.email.lower() and data.role != "admin":
        raise problem(409, "not_yourself", "email")  # nobody takes their own rights away by mistake
    clash = db.scalar(select(HrRole.id).where(HrRole.org_id == person.org_id, HrRole.email == email))
    if clash and clash != r.id:
        raise problem(409, "name_taken", "email")
    if data.role == "department_head":
        if not data.department_ids:
            raise problem(422, "required", "department_ids")
        known = set(db.scalars(select(Department.id).where(Department.org_id == person.org_id)))
        if any(d not in known for d in data.department_ids):
            raise problem(404, "not_found", "department_ids")
    r.email, r.role = email, data.role
    r.department_ids = [str(d) for d in data.department_ids] if data.role == "department_head" else []
    r.user_name = who(person)


@router.post("/hr-roles", status_code=201)
def add_role(data: RoleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = HrRole(org_id=person.org_id)
    _apply(db, person, r, data)
    db.add(r)
    db.commit()
    return role_out(db, r)


@router.put("/hr-roles/{role_id}")
def change_role(role_id: uuid.UUID, data: RoleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = db.scalar(select(HrRole).where(HrRole.id == role_id, HrRole.org_id == person.org_id))
    if r is None:
        raise problem(404, "not_found")
    _apply(db, person, r, data)
    db.commit()
    return role_out(db, r)


@router.delete("/hr-roles/{role_id}", status_code=204)
def remove_role(role_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = db.scalar(select(HrRole).where(HrRole.id == role_id, HrRole.org_id == person.org_id))
    if r is None:
        raise problem(404, "not_found")
    db.delete(r)
    db.commit()
    return Response(status_code=204)


@router.get("/change-log")
def change_log(employee_id: uuid.UUID | None = None, entity: str | None = None, before: str | None = None,
               person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The latest changes (200 at a time; pass the last created_at as before for more)."""
    _admin_or_auditor(person)
    query = select(ChangeLog).where(ChangeLog.org_id == person.org_id)
    if employee_id:
        query = query.where(ChangeLog.employee_id == employee_id)
    if entity:
        query = query.where(ChangeLog.entity == entity)
    if before:
        query = query.where(ChangeLog.created_at < before)
    rows = db.scalars(query.order_by(ChangeLog.created_at.desc()).limit(200)).all()
    pay = person.can("read_pay")
    return [{"id": str(c.id), "entity": c.entity, "entity_id": c.entity_id, "employee_id": str(c.employee_id) if c.employee_id else None,
             "action": c.action, "changes": c.changes, "label": c.label, "user_name": c.user_name, "user_email": c.user_email,
             "created_at": c.created_at.isoformat()} for c in rows if pay or c.entity not in PAY_ENTITIES]


@router.get("/access-log")
def access_log(employee_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _admin_or_auditor(person)
    rows = db.scalars(select(AccessLog).where(AccessLog.org_id == person.org_id, AccessLog.employee_id == employee_id)
                      .order_by(AccessLog.created_at.desc()).limit(300))
    return [{"what": a.what, "user_name": a.user_name, "user_email": a.user_email, "created_at": a.created_at.isoformat()} for a in rows]
