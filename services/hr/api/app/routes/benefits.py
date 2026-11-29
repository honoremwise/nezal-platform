"""Benefits and the company's own fields on employee records.

Benefits: HR describes each plan (health insurance, life cover, pension top-up, meals...) with its monthly cost
for the employee (plus per dependant) and for the employer, in a pay group's currency. HR enrols people, or
people ask to join a plan open to requests and HR approves. When the plan says so, payroll takes the
employee's part as a deduction and shows the employer's part as an employer contribution, every month the
person is in the plan.

Custom fields: HR adds fields to employee records (text, number, date, a choice, yes/no), in a section, and
chooses whether the employee sees them and may fill them in.
"""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import richtext
from .. import notify
from ..auth import Person, current_person, manager
from ..models import BenefitEnrollment, BenefitPlan, Contract, CustomField, Employee, PayGroup, Position
from .api import clean, my_employee, problem, rich, tenant_db, today, who
from .employees import current_contract, get_employee
from .payroll import decimals, get_group

router = APIRouter(prefix="/api")


# ---------- plans ----------

class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    pay_group_id: uuid.UUID
    kind: Literal["health", "life", "pension", "transport", "meal", "education", "other"] = "health"
    provider: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=6_000_000)  # formatted text (pictures inside)
    employee_cost: int = Field(default=0, ge=0, le=2_000_000_000)
    employer_cost: int = Field(default=0, ge=0, le=2_000_000_000)
    dependant_cost: int = Field(default=0, ge=0, le=2_000_000_000)
    deduct_in_payroll: bool = True
    pre_tax: bool = False
    deduction_type: Literal["contribution", "withholding"] = "withholding"
    open_to_requests: bool = True
    position_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)  # everyone in these positions gets it
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def plan_out(p: BenefitPlan, members: int | None = None) -> dict:
    g = p.pay_group
    data = {"id": str(p.id), "name": p.name, "pay_group_id": str(p.pay_group_id), "pay_group": g.name, "currency": g.currency,
            "decimals": decimals(g), "kind": p.kind, "provider": p.provider, "description": richtext.show(p.description),
            "employee_cost": p.employee_cost, "employer_cost": p.employer_cost, "dependant_cost": p.dependant_cost,
            "deduct_in_payroll": p.deduct_in_payroll, "pre_tax": p.pre_tax, "deduction_type": p.deduction_type,
            "open_to_requests": p.open_to_requests, "is_active": p.is_active, "position_ids": p.position_ids or []}
    if members is not None:
        data["members"] = members
    return data


def _plan(db: Session, person: Person, plan_id: uuid.UUID) -> BenefitPlan:
    p = db.scalar(select(BenefitPlan).where(BenefitPlan.id == plan_id, BenefitPlan.org_id == person.org_id))
    if p is None:
        raise problem(404, "not_found")
    return p


def _apply(db: Session, person: Person, p: BenefitPlan, data: PlanIn) -> None:
    g = get_group(db, person, data.pay_group_id)
    clash = db.scalar(select(BenefitPlan.id).where(BenefitPlan.org_id == person.org_id, BenefitPlan.name == data.name))
    if clash and clash != p.id:
        raise problem(409, "name_taken", "name")
    p.name, p.pay_group_id, p.pay_group, p.kind = data.name, g.id, g, data.kind
    p.provider, p.description = clean(data.provider), rich(data.description, 2000, "description")
    p.employee_cost, p.employer_cost, p.dependant_cost = data.employee_cost, data.employer_cost, data.dependant_cost
    p.deduct_in_payroll, p.pre_tax, p.deduction_type = data.deduct_in_payroll, data.pre_tax, data.deduction_type
    p.open_to_requests, p.is_active = data.open_to_requests, data.is_active
    wanted = set(data.position_ids)
    found = {pos.id: pos for pos in db.scalars(select(Position).where(Position.org_id == person.org_id, Position.id.in_(wanted)))} if wanted else {}
    if len(found) != len(wanted):
        raise problem(404, "not_found", "position_ids")
    if any(pos.pay_group_id != g.id for pos in found.values()):
        raise problem(422, "position_other_group", "position_ids")  # the plan's costs are in this pay group's currency
    p.position_ids = [str(x) for x in data.position_ids]


def by_position(db: Session, p: BenefitPlan, on: date) -> list[Employee]:
    """Active people whose contract on this day is for one of the plan's positions."""
    ids = [uuid.UUID(x) for x in p.position_ids or []]
    if not ids:
        return []
    rows = db.scalars(select(Employee).join(Contract, Contract.employee_id == Employee.id).where(
        Employee.org_id == p.org_id, Employee.status == "active", Contract.position_id.in_(ids), Contract.start_date <= on,
        or_(Contract.end_date.is_(None), Contract.end_date >= on))).unique().all()
    return list(rows)


def position_row(p: BenefitPlan, e: Employee, position: str | None) -> dict:
    """A member through their position (not a row of their own)."""
    return {"id": f"position:{p.id}:{e.id}", "plan_id": str(p.id), "plan": p.name, "kind": p.kind, "employee_id": str(e.id),
            "employee": e.full_name, "status": "position", "position": position, "start_date": None, "end_date": None,
            "dependants": 0, "dependant_names": None, "note": None, "employee_monthly": p.employee_cost,
            "employer_monthly": p.employer_cost, "currency": p.pay_group.currency, "decimals": decimals(p.pay_group),
            "in_payroll": p.deduct_in_payroll, "user_name": ""}


def _position_name(db: Session, e: Employee) -> str | None:
    c = current_contract(db, e.id)
    pos = db.get(Position, c.position_id) if c and c.position_id else None
    return pos.name if pos else None


def _in_plan(on: date):
    return (BenefitEnrollment.status == "active") & (BenefitEnrollment.start_date <= on) & (
        or_(BenefitEnrollment.end_date.is_(None), BenefitEnrollment.end_date >= on))


@router.get("/benefits/plans")
def list_plans(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(BenefitPlan).where(BenefitPlan.org_id == person.org_id).order_by(BenefitPlan.name)).all()
    if not person.can("read_pay"):
        return [plan_out(p) for p in rows if p.is_active]
    now = today()
    members: dict = {}
    for pid, eid in db.execute(select(BenefitEnrollment.plan_id, BenefitEnrollment.employee_id).where(
            BenefitEnrollment.org_id == person.org_id, _in_plan(now))):
        members.setdefault(pid, set()).add(eid)
    for p in rows:
        members.setdefault(p.id, set()).update(e.id for e in by_position(db, p, now))
    return [plan_out(p, len(members.get(p.id, ()))) for p in rows]


@router.post("/benefits/plans", status_code=201)
def create_plan(data: PlanIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = BenefitPlan(org_id=person.org_id)
    _apply(db, person, p, data)
    db.add(p)
    db.commit()
    return plan_out(p, len(by_position(db, p, today())))  # new plans have nobody else yet


@router.put("/benefits/plans/{plan_id}")
def update_plan(plan_id: uuid.UUID, data: PlanIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """New costs apply to payrolls made or updated from now on; approved payslips keep theirs."""
    p = _plan(db, person, plan_id)
    _apply(db, person, p, data)
    db.commit()
    return plan_out(p)


# ---------- who is in a plan ----------

def enrollment_out(e: BenefitEnrollment) -> dict:
    p = e.plan
    return {"id": str(e.id), "plan_id": str(e.plan_id), "plan": p.name, "kind": p.kind, "employee_id": str(e.employee_id),
            "employee": e.employee.full_name, "status": e.status, "start_date": e.start_date.isoformat(),
            "end_date": e.end_date.isoformat() if e.end_date else None, "dependants": e.dependants,
            "dependant_names": e.dependant_names, "note": e.note, "employee_monthly": e.employee_monthly,
            "employer_monthly": p.employer_cost, "currency": p.pay_group.currency, "decimals": decimals(p.pay_group),
            "in_payroll": p.deduct_in_payroll, "user_name": e.user_name}


class EnrollIn(BaseModel):
    plan_id: uuid.UUID
    employee_id: uuid.UUID
    start_date: date
    end_date: date | None = None
    dependants: int = Field(default=0, ge=0, le=20)
    dependant_names: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)


def _overlap(db: Session, plan_id: uuid.UUID, employee_id: uuid.UUID, start: date, end: date | None, skip: uuid.UUID | None = None) -> bool:
    query = select(BenefitEnrollment.id).where(
        BenefitEnrollment.plan_id == plan_id, BenefitEnrollment.employee_id == employee_id,
        BenefitEnrollment.status.in_(("active", "requested")),
        or_(BenefitEnrollment.end_date.is_(None), BenefitEnrollment.end_date >= start))
    if end is not None:
        query = query.where(BenefitEnrollment.start_date <= end)
    if skip is not None:
        query = query.where(BenefitEnrollment.id != skip)
    return db.scalar(query.limit(1)) is not None


@router.get("/benefits/enrollments")
def list_enrollments(plan_id: uuid.UUID | None = None, status: str | None = None, person: Person = Depends(manager),
                     db: Session = Depends(tenant_db)):
    query = select(BenefitEnrollment).join(Employee, BenefitEnrollment.employee_id == Employee.id).where(BenefitEnrollment.org_id == person.org_id)
    if plan_id:
        query = query.where(BenefitEnrollment.plan_id == plan_id)
    if status in ("requested", "active", "ended", "declined"):
        query = query.where(BenefitEnrollment.status == status)
    rows = [enrollment_out(e) for e in db.scalars(query.order_by(Employee.first_name, BenefitEnrollment.start_date.desc()))]
    if status in (None, "", "active"):
        plans = db.scalars(select(BenefitPlan).where(BenefitPlan.org_id == person.org_id, BenefitPlan.is_active.is_(True),
                                                     *([BenefitPlan.id == plan_id] if plan_id else []))).all()
        own = {(r["plan_id"], r["employee_id"]) for r in rows if r["status"] == "active"}
        for p in plans:
            for e in by_position(db, p, today()):
                if (str(p.id), str(e.id)) not in own:
                    rows.append(position_row(p, e, _position_name(db, e)))
    return rows


@router.post("/benefits/enrollments", status_code=201)
def enroll(data: EnrollIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = _plan(db, person, data.plan_id)
    e = get_employee(db, person, data.employee_id)
    if data.end_date and data.end_date < data.start_date:
        raise problem(422, "dates_in_order", "end_date")
    if _overlap(db, p.id, e.id, data.start_date, data.end_date):
        raise problem(409, "already_enrolled")
    row = BenefitEnrollment(org_id=person.org_id, plan_id=p.id, plan=p, employee_id=e.id, employee=e, status="active",
                            start_date=data.start_date, end_date=data.end_date, dependants=data.dependants,
                            dependant_names=clean(data.dependant_names), note=clean(data.note), user_name=who(person))
    db.add(row)
    db.flush()
    notify.queue(db, person.org_id, e.email, f"You are in {p.name}",
                 f"Hello {e.first_name},\n\nYou are in the benefit \"{p.name}\" from {data.start_date:%d %b %Y}.", "benefit_added",
                 f"benefit-added:{row.id}")
    db.commit()
    return enrollment_out(row)


class EnrollmentChangeIn(BaseModel):
    action: Literal["approve", "decline", "end", "update"]
    start_date: date | None = None
    end_date: date | None = None
    dependants: int | None = Field(default=None, ge=0, le=20)
    dependant_names: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)


@router.put("/benefits/enrollments/{enrollment_id}")
def change_enrollment(enrollment_id: uuid.UUID, data: EnrollmentChangeIn, person: Person = Depends(manager),
                      db: Session = Depends(tenant_db)):
    row = db.scalar(select(BenefitEnrollment).where(BenefitEnrollment.id == enrollment_id, BenefitEnrollment.org_id == person.org_id))
    if row is None:
        raise problem(404, "not_found")
    if data.action in ("approve", "decline"):
        if row.status != "requested":
            raise problem(409, "already_decided")
        row.status = "active" if data.action == "approve" else "declined"
        if data.start_date:
            row.start_date = data.start_date
        word = "approved" if data.action == "approve" else "not approved"
        notify.queue(db, person.org_id, row.employee.email, f"Benefit request {word}: {row.plan.name}",
                     f"Hello {row.employee.first_name},\n\nYour request to join \"{row.plan.name}\" was {word}"
                     + (f", from {row.start_date:%d %b %Y}." if data.action == "approve" else ".")
                     + (f"\nNote: {clean(data.note)}" if data.note else ""), "benefit_decided", f"benefit-{data.action}:{row.id}")
    elif data.action == "end":
        end = data.end_date or today()
        if end < row.start_date:
            raise problem(422, "dates_in_order", "end_date")
        row.end_date = end
        if end < today():
            row.status = "ended"
    else:
        start, end = data.start_date or row.start_date, data.end_date if data.end_date is not None else row.end_date
        if end and end < start:
            raise problem(422, "dates_in_order", "end_date")
        if _overlap(db, row.plan_id, row.employee_id, start, end, skip=row.id):
            raise problem(409, "already_enrolled")
        row.start_date, row.end_date = start, end
        if data.dependants is not None:
            row.dependants = data.dependants
        if data.dependant_names is not None:
            row.dependant_names = clean(data.dependant_names)
    if data.note is not None and data.action != "decline":
        row.note = clean(data.note)
    db.commit()
    return enrollment_out(row)


# ---------- my benefits ----------

@router.get("/me/benefits")
def my_benefits(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    mine = my_employee(db, person)
    if mine is None:
        return {"mine": [], "available": []}
    rows = db.scalars(select(BenefitEnrollment).where(BenefitEnrollment.employee_id == mine.id)
                      .order_by(BenefitEnrollment.start_date.desc())).all()
    current = {r.plan_id for r in rows if r.status in ("active", "requested") and (r.end_date is None or r.end_date >= today())}
    mine_out = [enrollment_out(r) for r in rows]
    contract = current_contract(db, mine.id)
    if contract is not None and contract.position_id:
        position = db.get(Position, contract.position_id)
        for p in db.scalars(select(BenefitPlan).where(BenefitPlan.org_id == person.org_id, BenefitPlan.is_active.is_(True))):
            if str(contract.position_id) in (p.position_ids or []) and p.id not in current:
                mine_out.insert(0, position_row(p, mine, position.name if position else None))
                current.add(p.id)
    plans = db.scalars(select(BenefitPlan).where(BenefitPlan.org_id == person.org_id, BenefitPlan.is_active.is_(True),
                                                 BenefitPlan.open_to_requests.is_(True)).order_by(BenefitPlan.name)).all()
    return {"mine": mine_out, "available": [plan_out(p) for p in plans if p.id not in current]}


class RequestIn(BaseModel):
    plan_id: uuid.UUID
    start_date: date
    dependants: int = Field(default=0, ge=0, le=20)
    dependant_names: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)


@router.post("/me/benefits", status_code=201)
def ask_to_join(data: RequestIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    mine = my_employee(db, person)
    if mine is None:
        raise problem(404, "no_employee_record")
    p = _plan(db, person, data.plan_id)
    if not (p.is_active and p.open_to_requests):
        raise problem(409, "plan_closed")
    if _overlap(db, p.id, mine.id, data.start_date, None):
        raise problem(409, "already_enrolled")
    row = BenefitEnrollment(org_id=person.org_id, plan_id=p.id, plan=p, employee_id=mine.id, employee=mine, status="requested",
                            start_date=data.start_date, dependants=data.dependants, dependant_names=clean(data.dependant_names),
                            note=clean(data.note), user_name=who(person))
    db.add(row)
    db.flush()
    from ..models import Business
    notify.queue(db, person.org_id, notify.to_hr(db, person.org_id), f"Benefit request: {mine.full_name} for {p.name}",
                 f"{mine.full_name} asks to join \"{p.name}\" from {data.start_date:%d %b %Y}"
                 + (f" with {data.dependants} dependant(s)" if data.dependants else "") + ".\n"
                 + notify.link(db.get(Business, person.org_id).slug, "/benefits"), "benefit_request", f"benefit-request:{row.id}")
    db.commit()
    return enrollment_out(row)


def payroll_items(db: Session, employee_id: uuid.UUID, group: PayGroup, start: date, end: date,
                  position_id: uuid.UUID | None = None) -> list[dict]:
    """The benefit costs payroll takes in a period (once a month): the employee's part as a deduction, the
    employer's as an employer contribution. Plans given to the person's position count too."""
    rows = db.scalars(select(BenefitEnrollment).join(BenefitPlan).where(
        BenefitEnrollment.employee_id == employee_id, BenefitEnrollment.status.in_(("active", "ended")),
        BenefitEnrollment.start_date <= end, or_(BenefitEnrollment.end_date.is_(None), BenefitEnrollment.end_date >= start),
        BenefitPlan.pay_group_id == group.id, BenefitPlan.deduct_in_payroll.is_(True))).all()
    charged: list[tuple[str, BenefitPlan, int]] = [(str(e.id), e.plan, e.employee_monthly) for e in rows]
    if position_id is not None:
        have = {e.plan_id for e in rows}
        for p in db.scalars(select(BenefitPlan).where(BenefitPlan.pay_group_id == group.id, BenefitPlan.is_active.is_(True),
                                                      BenefitPlan.deduct_in_payroll.is_(True))):
            if str(position_id) in (p.position_ids or []) and p.id not in have:
                charged.append((f"position-{p.id}", p, p.employee_cost))
    out = []
    for key, p, employee_part in charged:
        common = {"method": "fixed", "rate": "0", "taxable": False, "social_base": True, "applies_to": "assigned", "order": 900}
        if employee_part:
            out.append({**common, "id": f"benefit:{key}", "name": p.name, "kind": "deduction", "amount": employee_part,
                        "pre_tax": p.pre_tax, "deduction_type": p.deduction_type})
        if p.employer_cost:
            out.append({**common, "id": f"benefit-er:{key}", "name": p.name, "kind": "employer", "amount": p.employer_cost,
                        "pre_tax": False, "deduction_type": "contribution"})
    return out


# ---------- custom fields ----------

class FieldIn(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    kind: Literal["text", "number", "date", "choice", "yes_no"] = "text"
    options: list[str] = Field(default_factory=list, max_length=50)
    section: Literal["personal", "job", "emergency", "other"] = "other"
    required: bool = False
    visible_to_employee: bool = True
    editable_by_employee: bool = False
    position: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def field_out(f: CustomField) -> dict:
    return {"id": str(f.id), "label": f.label, "kind": f.kind, "options": f.options or [], "section": f.section,
            "required": f.required, "visible_to_employee": f.visible_to_employee, "editable_by_employee": f.editable_by_employee,
            "position": f.position, "is_active": f.is_active}


def _field_apply(db: Session, person: Person, f: CustomField, data: FieldIn) -> None:
    clash = db.scalar(select(CustomField.id).where(CustomField.org_id == person.org_id, CustomField.label == data.label))
    if clash and clash != f.id:
        raise problem(409, "name_taken", "label")
    options = [o.strip()[:80] for o in data.options if o.strip()]
    if data.kind == "choice" and len(options) < 2:
        raise problem(422, "choice_options", "options")
    f.label, f.kind, f.options, f.section = data.label, data.kind, options if data.kind == "choice" else [], data.section
    f.required, f.visible_to_employee, f.position, f.is_active = data.required, data.visible_to_employee, data.position, data.is_active
    f.editable_by_employee = data.editable_by_employee and data.visible_to_employee


@router.get("/custom-fields")
def list_fields(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(CustomField).where(CustomField.org_id == person.org_id).order_by(CustomField.section, CustomField.position, CustomField.label))
    return [field_out(f) for f in rows]


@router.post("/custom-fields", status_code=201)
def create_field(data: FieldIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    f = CustomField(org_id=person.org_id)
    _field_apply(db, person, f, data)
    db.add(f)
    db.commit()
    return field_out(f)


@router.put("/custom-fields/{field_id}")
def update_field(field_id: uuid.UUID, data: FieldIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    f = db.scalar(select(CustomField).where(CustomField.id == field_id, CustomField.org_id == person.org_id))
    if f is None:
        raise problem(404, "not_found")
    _field_apply(db, person, f, data)
    db.commit()
    return field_out(f)


@router.delete("/custom-fields/{field_id}", status_code=204)
def delete_field(field_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Removes the field and its values from every record."""
    f = db.scalar(select(CustomField).where(CustomField.id == field_id, CustomField.org_id == person.org_id))
    if f is None:
        raise problem(404, "not_found")
    for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id)):
        if str(f.id) in (e.custom_fields or {}):
            e.custom_fields = {k: v for k, v in e.custom_fields.items() if k != str(f.id)}
    db.delete(f)
    db.commit()
    return Response(status_code=204)


def _viewer(db: Session, person: Person, employee_id: uuid.UUID) -> tuple[Employee, bool]:
    """The employee, and whether the viewer is HR (else it is the person themselves)."""
    if person.can_manage:
        return get_employee(db, person, employee_id), True
    mine = my_employee(db, person)
    if mine is None or mine.id != employee_id:
        raise problem(404, "not_found")
    return mine, False


@router.get("/employees/{employee_id}/custom-fields")
def employee_fields(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e, hr = _viewer(db, person, employee_id)
    rows = db.scalars(select(CustomField).where(CustomField.org_id == person.org_id, CustomField.is_active.is_(True))
                      .order_by(CustomField.section, CustomField.position, CustomField.label)).all()
    values = e.custom_fields or {}
    return [{**field_out(f), "value": values.get(str(f.id)), "can_edit": hr or f.editable_by_employee}
            for f in rows if hr or f.visible_to_employee]


def _clean_value(f: CustomField, value):
    if value is None or value == "":
        return None
    try:
        if f.kind == "number":
            number = float(str(value).replace(",", "."))
            return int(number) if number.is_integer() else number
        if f.kind == "date":
            return date.fromisoformat(str(value)).isoformat()
        if f.kind == "yes_no":
            if isinstance(value, bool):
                return value
            return str(value).lower() in ("true", "yes", "1", "oui", "yego", "ndiyo")
        if f.kind == "choice":
            if value not in f.options:
                raise ValueError
            return value
        return str(value).strip()[:500] or None
    except (ValueError, TypeError):
        raise problem(422, "invalid", f"custom.{f.id}") from None


class ValuesIn(BaseModel):
    values: dict[str, object] = Field(default_factory=dict)


@router.put("/employees/{employee_id}/custom-fields")
def save_employee_fields(employee_id: uuid.UUID, data: ValuesIn, person: Person = Depends(current_person),
                         db: Session = Depends(tenant_db)):
    e, hr = _viewer(db, person, employee_id)
    fields = {str(f.id): f for f in db.scalars(select(CustomField).where(CustomField.org_id == person.org_id, CustomField.is_active.is_(True)))}
    values = dict(e.custom_fields or {})
    for key, value in data.values.items():
        f = fields.get(key)
        if f is None:
            raise problem(404, "not_found", f"custom.{key}")
        if not hr and not f.editable_by_employee:
            raise problem(403, "forbidden", f"custom.{key}")
        cleaned = _clean_value(f, value)
        if cleaned is None:
            if f.required and hr:
                raise problem(422, "required", f"custom.{key}")
            values.pop(key, None)
        else:
            values[key] = cleaned
    e.custom_fields = values
    db.commit()
    return employee_fields(employee_id, person, db)
