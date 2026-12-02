"""/api/employees: people, their details and contracts.

Owners and administrators manage everyone. Staff see only their own record (/api/me/employee),
matched by the email they sign in to Nezal with.
"""

import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, object_session

from ..auth import Person, current_person, manager
from ..events import tell_left
from .. import checklists
from ..models import Contract, Employee, PayGroup, Position, monthly_salary, utcnow
from ..payroll import COUNTRIES
from .api import clean, get_department, my_employee, problem, tenant_db, today, who
from .photos import photo_url

router = APIRouter(prefix="/api")


def _digits(value: str | None, length: int, field: str) -> str | None:
    value = "".join((value or "").split())
    if not value:
        return None
    if not value.isdigit() or len(value) != length:
        raise problem(422, f"{field}_format", field)
    return value


def current_contract(db: Session, employee_id: uuid.UUID, on: date | None = None) -> Contract | None:
    on = on or today()
    return db.scalar(select(Contract).where(
        Contract.employee_id == employee_id, Contract.start_date <= on,
        or_(Contract.end_date.is_(None), Contract.end_date >= on)).order_by(Contract.start_date.desc()).limit(1))


def contract_out(c: Contract, on: date | None = None) -> dict:
    on = on or today()
    db = object_session(c)
    pos = db.get(Position, c.position_id) if db is not None and c.position_id else None
    return {"id": str(c.id), "kind": c.kind, "position": pos.name if pos else None, "level": pos.level if pos else None, "job_title": c.job_title, "start_date": c.start_date.isoformat(),
            "end_date": c.end_date.isoformat() if c.end_date else None,
            "probation_end": c.probation_end.isoformat() if c.probation_end else None,
            "position_id": str(c.position_id) if c.position_id else None, "pay_basis": c.pay_basis, "gross_salary": monthly_salary(c, pos), "hourly_rate": c.hourly_rate,
            # The position's level salary, and whether this person has their own agreed salary instead, or their own
            # index value (an exception to the company's index value).
            "level_salary": pos.basic if pos is not None and pos.scale_id else None, "own_salary": c.own_salary,
            "index": pos.index if pos is not None and pos.scale_id else None,
            "company_index_value": pos.index_value if pos is not None and pos.scale_id else None,
            "index_value": c.index_value if not c.own_salary else None,
            "hours_per_week": c.hours_per_week, "note": c.note,
            "user_name": c.user_name, "current": c.start_date <= on and (c.end_date is None or c.end_date >= on)}


def employee_out(db: Session, e: Employee, private: bool = True) -> dict:
    data = {
        "id": str(e.id), "code": e.code, "first_name": e.first_name, "last_name": e.last_name, "full_name": e.full_name,
        "gender": e.gender, "phone": e.phone, "email": e.email,
        "department_id": str(e.department_id) if e.department_id else None,
        "department": e.department.name if e.department else None, "job_title": e.job_title,
        "manager_id": str(e.manager_id) if e.manager_id else None, "manager": e.manager.full_name if e.manager else None,
        "hire_date": e.hire_date.isoformat(), "status": e.status,
        "left_on": e.left_on.isoformat() if e.left_on else None, "left_reason": e.left_reason,
        "anonymised_at": e.anonymised_at.isoformat() if e.anonymised_at else None, "photo": photo_url(e),
    }
    g = pay_group_of(db, e)
    country = g.country if g else "RW"
    data.update({"pay_group_id": str(g.id) if g else None, "pay_group": g.name if g else None, "country": country,
                 "currency": COUNTRIES[country]["currency"], "decimals": COUNTRIES[country]["decimals"]})
    if private:
        contract = current_contract(db, e.id)
        data.update({
            "date_of_birth": e.date_of_birth.isoformat() if e.date_of_birth else None, "national_id": e.national_id,
            "rssb_number": e.rssb_number, "tin": e.tin, "declares_tax": e.declares_tax, "address": e.address, "emergency_name": e.emergency_name,
            "emergency_phone": e.emergency_phone, "bank_name": e.bank_name, "bank_account": e.bank_account,
            "momo_number": e.momo_number, "note": e.note,
            "pending_payment": ({**e.pending_payment, "by": e.pending_payment_by,
                                 "at": e.pending_payment_at.isoformat() if e.pending_payment_at else None} if e.pending_payment else None), "overtime_eligible": e.overtime_eligible,
            "w4_filing_status": e.w4_filing_status, "w4_step2": e.w4_step2, "w4_credits": e.w4_credits,
            "w4_other_income": e.w4_other_income, "w4_deductions": e.w4_deductions, "w4_extra": e.w4_extra,
            "contract": contract_out(contract) if contract else None,
        })
    return data


class EmployeeIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    gender: Literal["female", "male"] | None = None
    date_of_birth: date | None = None
    national_id: str | None = Field(default=None, max_length=24)
    rssb_number: str | None = Field(default=None, max_length=20)
    tin: str | None = Field(default=None, max_length=12)
    phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=200)
    department_id: uuid.UUID | None = None
    job_title: str | None = Field(default=None, max_length=80)
    manager_id: uuid.UUID | None = None  # reports to
    hire_date: date
    emergency_name: str | None = Field(default=None, max_length=120)
    emergency_phone: str | None = Field(default=None, max_length=32)
    bank_name: str | None = Field(default=None, max_length=80)
    bank_account: str | None = Field(default=None, max_length=40)
    momo_number: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=500)
    pay_group_id: uuid.UUID | None = None
    overtime_eligible: bool = True
    # US Form W-4; money in cents.
    w4_filing_status: Literal["single", "married", "head"] | None = None
    w4_step2: bool = False
    w4_credits: int = Field(default=0, ge=0, le=100_000_000)
    w4_other_income: int = Field(default=0, ge=0, le=1_000_000_000)
    w4_deductions: int = Field(default=0, ge=0, le=1_000_000_000)
    w4_extra: int = Field(default=0, ge=0, le=100_000_000)

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _apply(db: Session, person: Person, e: Employee, data: EmployeeIn) -> None:
    if data.department_id is not None:
        get_department(db, person, data.department_id)
    if data.manager_id is not None:
        boss = get_employee(db, person, data.manager_id)
        # Nobody reports to themselves, directly or through others.
        seen, step = set(), boss
        while step is not None and step.id not in seen:
            if e.id is not None and step.id == e.id:
                raise problem(422, "manager_loop", "manager_id")
            seen.add(step.id)
            step = step.manager
    if data.date_of_birth and data.date_of_birth >= data.hire_date:
        raise problem(422, "birth_after_hire", "date_of_birth")
    email = str(data.email).lower() if data.email else None
    if email:
        query = select(Employee.id).where(Employee.org_id == person.org_id, func.lower(Employee.email) == email,
                                          Employee.status == "active")
        if e.id is not None:
            query = query.where(Employee.id != e.id)
        if db.scalar(query) is not None:
            raise problem(409, "email_taken", "email")
    national_id = _digits(data.national_id, 16, "national_id")
    if national_id:
        query = select(Employee.id).where(Employee.org_id == person.org_id, Employee.national_id == national_id)
        if e.id is not None:
            query = query.where(Employee.id != e.id)
        if db.scalar(query) is not None:
            raise problem(409, "national_id_taken", "national_id")
    e.first_name, e.last_name, e.gender, e.date_of_birth = data.first_name, data.last_name, data.gender, data.date_of_birth
    e.national_id, e.tin = national_id, _digits(data.tin, 9, "tin")
    e.rssb_number, e.phone, e.email, e.address = clean(data.rssb_number), clean(data.phone), email, clean(data.address)
    e.department_id, e.job_title, e.hire_date = data.department_id, clean(data.job_title), data.hire_date
    e.manager_id = data.manager_id
    e.emergency_name, e.emergency_phone = clean(data.emergency_name), clean(data.emergency_phone)
    _payment_details(db, person, e, {"bank_name": clean(data.bank_name), "bank_account": clean(data.bank_account),
                                     "momo_number": clean(data.momo_number)})
    e.note = clean(data.note)
    if data.pay_group_id is not None:
        group = db.scalar(select(PayGroup).where(PayGroup.id == data.pay_group_id, PayGroup.org_id == person.org_id))
        if group is None:
            raise problem(404, "not_found", "pay_group_id")
        e.pay_group_id, e.pay_group = group.id, group
    else:
        e.pay_group_id, e.pay_group = None, None
    e.overtime_eligible = data.overtime_eligible
    e.w4_filing_status, e.w4_step2, e.w4_credits = data.w4_filing_status, data.w4_step2, data.w4_credits
    e.w4_other_income, e.w4_deductions, e.w4_extra = data.w4_other_income, data.w4_deductions, data.w4_extra


def pay_group_of(db: Session, e: Employee) -> PayGroup | None:
    """The person's pay group, or the business's first one."""
    if e.pay_group is not None:
        return e.pay_group
    return db.scalar(select(PayGroup).where(PayGroup.org_id == e.org_id).order_by(PayGroup.created_at, PayGroup.id).limit(1))


def get_employee(db: Session, person: Person, employee_id: uuid.UUID) -> Employee:
    found = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.org_id == person.org_id))
    if found is None:
        raise problem(404, "not_found", "employee_id")
    return found


@router.get("/employees")
def list_employees(q: str = "", department_id: uuid.UUID | None = None, status: str = "active",
                   person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    query = select(Employee).where(Employee.org_id == person.org_id)
    if status in ("active", "left"):
        query = query.where(Employee.status == status)
    if department_id is not None:
        query = query.where(Employee.department_id == department_id)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.where(or_(func.lower(Employee.first_name + " " + Employee.last_name).like(like),
                                func.lower(func.coalesce(Employee.phone, "")).like(like),
                                func.lower(func.coalesce(Employee.job_title, "")).like(like),
                                func.lower(func.coalesce(Employee.email, "")).like(like)))
    rows = db.scalars(query.order_by(Employee.first_name, Employee.last_name).limit(1000)).all()
    out = []
    for e in rows:
        c = current_contract(db, e.id)
        out.append({**employee_out(db, e, private=False), "contract_kind": c.kind if c else None,
                    "contract_end": c.end_date.isoformat() if c and c.end_date else None})
    return out


@router.post("/employees", status_code=201)
def create_employee(data: EmployeeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"employees:{person.org_id}"})
    number = (db.scalar(select(func.max(Employee.number)).where(Employee.org_id == person.org_id)) or 0) + 1
    employee = Employee(org_id=person.org_id, number=number, status="active")
    _apply(db, person, employee, data)
    db.add(employee)
    try:
        db.flush()
        checklists.start(db, employee, "onboarding", who(person))  # the joining checklists start by themselves
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "national_id_taken", "national_id")
    db.refresh(employee)
    return employee_out(db, employee)


@router.get("/employees/{employee_id}")
def get_employee_(employee_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    e = get_employee(db, person, employee_id)
    data = employee_out(db, e)
    data["checklists"] = checklists.progress(db, e.id)  # joining / leaving: how many tasks are done
    if not person.can("read_pay") and data.get("contract"):
        data["contract"] = {**data["contract"], "gross_salary": None, "hourly_rate": None, "level_salary": None,
                            "index_value": None, "company_index_value": None}  # HR officers do not see pay
    from ..audit import viewed
    viewed(db, person, e.id, "record")
    return data


PAYMENT_FIELDS = ("bank_name", "bank_account", "momo_number")


def _masked(value: str | None) -> str:
    return ("•" * max(0, len(value) - 4) + value[-4:]) if value else "–"


def _payment_details(db: Session, person: Person, e: Employee, wanted: dict) -> None:
    """New records take their payment details at once. A change on an existing record waits for a second person when
    the company asks for it (Settings), and the employee is told in any case: the usual payroll fraud is changing an
    account just before payday."""
    from .. import notify
    from ..models import Business

    current = {k: getattr(e, k) for k in PAYMENT_FIELDS}
    if wanted == current:
        return  # nothing changes (a change already waiting stays)
    if e.id is None or not any(current.values()):
        for k, v in wanted.items():  # a new record, or the first details given: nothing to divert yet
            setattr(e, k, v)
        return
    business = db.get(Business, person.org_id)
    shown = f"bank {wanted['bank_name'] or ''} {_masked(wanted['bank_account'])}, mobile money {_masked(wanted['momo_number'])}"
    if e.pending_payment == wanted:
        return
    if business.confirm_payment_changes and any(current.values()):
        e.pending_payment, e.pending_payment_by = wanted, who(person)
        e.pending_payment_by_id, e.pending_payment_at = str(person.user_id), utcnow()
        notify.queue(db, person.org_id, e.email, "Your payment details are being changed",
                     f"Hello {e.first_name},\n\n{who(person)} asked to change where your pay goes to: {shown}.\n"
                     "It applies once a second person confirms it. If you did not ask for this, tell HR straight away.",
                     "payment_change_asked", f"payment-ask:{e.id}:{utcnow().isoformat()}")
        notify.queue(db, person.org_id, business.hr_email, f"To confirm: new payment details for {e.full_name}",
                     f"{who(person)} asked to change {e.full_name}'s payment details. Another person must confirm it.\n"
                     f"{notify.link(business.slug, f'/employees/{e.id}')}", "payment_change_confirm", f"payment-confirm:{e.id}:{utcnow().isoformat()}")
        return
    for k, v in wanted.items():
        setattr(e, k, v)
    notify.queue(db, person.org_id, e.email, "Your payment details changed",
                 f"Hello {e.first_name},\n\n{who(person)} changed where your pay goes to: {shown}.\n"
                 "If you did not ask for this, tell HR straight away.", "payment_changed", f"payment-changed:{e.id}:{utcnow().isoformat()}")


@router.post("/employees/{employee_id}/payment-details/{decision}")
def decide_payment_details(employee_id: uuid.UUID, decision: Literal["confirm", "reject"], person: Person = Depends(manager),
                           db: Session = Depends(tenant_db)):
    """A second person confirms (or rejects) a change of payment details; the person who asked cannot confirm it."""
    from .. import notify

    e = get_employee(db, person, employee_id)
    if not e.pending_payment:
        raise problem(409, "nothing_pending")
    if decision == "confirm":
        if e.pending_payment_by_id == str(person.user_id):
            raise problem(409, "confirm_other_person")
        for k in PAYMENT_FIELDS:
            setattr(e, k, e.pending_payment.get(k))
        notify.queue(db, person.org_id, e.email, "Your payment details changed",
                     f"Hello {e.first_name},\n\nThe change of where your pay goes to, asked by {e.pending_payment_by}, was "
                     f"confirmed by {who(person)}. If you did not ask for it, tell HR straight away.", "payment_changed",
                     f"payment-changed:{e.id}:{utcnow().isoformat()}")
    e.pending_payment, e.pending_payment_by, e.pending_payment_by_id, e.pending_payment_at = None, None, None, None
    db.commit()
    return employee_out(db, e)


@router.patch("/employees/{employee_id}")
def update_employee(employee_id: uuid.UUID, data: EmployeeIn, person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    employee = get_employee(db, person, employee_id)
    if employee.anonymised_at is not None:
        raise problem(409, "already_erased")  # nothing comes back to an erased record
    _apply(db, person, employee, data)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "national_id_taken", "national_id")
    db.refresh(employee)
    return employee_out(db, employee)


class LeftIn(BaseModel):
    left_on: date
    reason: str | None = Field(default=None, max_length=200)


@router.post("/employees/{employee_id}/left")
def employee_left(employee_id: uuid.UUID, data: LeftIn, person: Person = Depends(manager),
                  db: Session = Depends(tenant_db)):
    """The employee leaves the business: their contract ends that day. The record stays."""
    employee = get_employee(db, person, employee_id)
    if employee.status == "left":
        raise problem(409, "already_left")
    if data.left_on < employee.hire_date:
        raise problem(422, "left_before_hire", "left_on")
    for c in db.scalars(select(Contract).where(Contract.employee_id == employee.id)):
        if c.start_date > data.left_on:
            raise problem(409, "contract_after_leaving", "left_on")
        if c.end_date is None or c.end_date > data.left_on:
            c.end_date = data.left_on
    employee.status, employee.left_on, employee.left_reason = "left", data.left_on, clean(data.reason)
    tell_left(db, employee)
    checklists.start(db, employee, "offboarding", who(person))  # the leaving checklists start by themselves
    db.commit()
    db.refresh(employee)
    return employee_out(db, employee)


@router.get("/me/employee")
def my_record(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Staff see their own record (with their contract), nothing about others."""
    employee = my_employee(db, person)
    if employee is None:
        raise problem(404, "no_employee_record")
    out = employee_out(db, employee)
    for hidden in ("note",):
        out.pop(hidden, None)
    return out


# ---------- contracts ----------

class ContractIn(BaseModel):
    kind: Literal["permanent", "fixed_term", "casual", "internship", "consultant"]
    job_title: str | None = Field(default=None, max_length=80)
    start_date: date
    end_date: date | None = None
    probation_end: date | None = None
    position_id: uuid.UUID | None = None
    pay_basis: Literal["salary", "hourly"] = "salary"
    gross_salary: int = Field(default=0, ge=0, le=2_000_000_000)  # salary per month, in the pay group's smallest unit
    # This person's own index value (an exception to the company's), on a position on a scale: paid index x value.
    index_value: int | None = Field(default=None, gt=0, le=100_000_000)
    hourly_rate: int | None = Field(default=None, gt=0, le=100_000_000)
    hours_per_week: int = Field(default=45, ge=1, le=84)
    note: str | None = Field(default=None, max_length=500)


@router.get("/employees/{employee_id}/contracts")
def list_contracts(employee_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    employee = get_employee(db, person, employee_id)
    from ..audit import viewed
    viewed(db, person, employee.id, "contracts")
    rows = db.scalars(select(Contract).where(Contract.employee_id == employee.id).order_by(Contract.start_date.desc()))
    return [contract_out(c) for c in rows]


@router.post("/employees/{employee_id}/contracts", status_code=201)
def add_contract(employee_id: uuid.UUID, data: ContractIn, person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    """A new contract (renewal, raise, new position). The contract before it ends the day before."""
    employee = get_employee(db, person, employee_id)
    if employee.status == "left":
        raise problem(409, "already_left")
    if data.start_date < employee.hire_date:
        raise problem(422, "contract_before_hire", "start_date")
    if data.end_date is not None and data.end_date < data.start_date:
        raise problem(422, "dates_in_order", "end_date")
    if data.kind == "fixed_term" and data.end_date is None:
        raise problem(422, "end_date_required", "end_date")
    if data.probation_end is not None and data.probation_end < data.start_date:
        raise problem(422, "dates_in_order", "probation_end")
    position = None
    if data.position_id is not None:
        position = db.scalar(select(Position).where(Position.id == data.position_id, Position.org_id == person.org_id))
        if position is None:
            raise problem(404, "not_found", "position_id")
    gross_salary = data.gross_salary
    if data.index_value is not None:
        # An exception: index x this person's own index value. Only for a salary on a position on a scale.
        if data.pay_basis != "salary" or position is None or not position.scale_id or not position.index:
            raise problem(422, "index_value_needs_scale", "index_value")
        gross_salary = position.index * data.index_value
    if position is not None and data.pay_basis == "salary" and not gross_salary:
        gross_salary = position.basic  # the position's salary (its level salary on a scale)
    # A salary agreed with this person that differs from the level salary is theirs: it is paid as it is and
    # does not follow later changes to the level. The same amount as the level follows the level.
    own = bool(data.index_value is None and data.pay_basis == "salary" and position is not None and position.scale_id
               and position.basic and gross_salary != position.basic)
    if data.pay_basis == "hourly" and not data.hourly_rate:
        raise problem(422, "hourly_rate_required", "hourly_rate")
    previous = db.scalars(select(Contract).where(Contract.employee_id == employee.id)).all()
    for c in previous:
        if c.start_date >= data.start_date:
            raise problem(409, "contract_overlaps", "start_date")
        if c.end_date is None or c.end_date >= data.start_date:
            c.end_date = data.start_date - timedelta(days=1)
    contract = Contract(org_id=person.org_id, employee_id=employee.id, kind=data.kind, job_title=clean(data.job_title),
                        start_date=data.start_date, end_date=data.end_date, probation_end=data.probation_end,
                        position_id=position.id if position else None,
                        pay_basis=data.pay_basis, gross_salary=gross_salary if data.pay_basis == "salary" else 0, own_salary=own,
                        index_value=data.index_value,
                        hourly_rate=data.hourly_rate if data.pay_basis == "hourly" else None,
                        hours_per_week=data.hours_per_week, note=clean(data.note),
                        user_name=who(person))
    db.add(contract)
    if position is not None and not contract.job_title:
        contract.job_title = position.name
    if position is not None and position.department_id and employee.department_id is None:
        employee.department_id = position.department_id  # the position's unit
    if contract.job_title:
        employee.job_title = contract.job_title
    db.commit()
    return contract_out(contract)
