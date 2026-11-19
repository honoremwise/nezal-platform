"""Positions (unit, level, index, index value, salary components) and the register of charges recorded
for people before the pay run (bonuses, loan repayments, other withholdings)."""

import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import Department, EmployeeCharge, Grade, PayGroup, PayItem, PayrollRun, Position, PositionItem
from .api import clean, problem, tenant_db, today, who
from .employees import get_employee
from .payroll import decimals, get_group, group_of, parse_month

router = APIRouter(prefix="/api")


# ---------- positions ----------

class PositionItemIn(BaseModel):
    item_id: uuid.UUID
    method: Literal["fixed", "percent_basic", "percent_gross"] = "fixed"
    amount: int = Field(default=0, ge=0, le=2_000_000_000)
    rate: str = Field(default="0", max_length=10)


class PositionIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    pay_group_id: uuid.UUID
    department_id: uuid.UUID | None = None  # the unit
    grade_id: uuid.UUID | None = None  # a level of the salary scale: level, index and index value come from it
    level: str | None = Field(default=None, max_length=20)
    index: int | None = Field(default=None, ge=1, le=1_000_000)
    index_value: int | None = Field(default=None, ge=1, le=1_000_000_000)
    base_salary: int = Field(default=0, ge=0, le=2_000_000_000)
    is_active: bool = True
    items: list[PositionItemIn] = Field(default_factory=list, max_length=40)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def position_out(p: Position, people: int | None = None) -> dict:
    g = p.pay_group
    data = {"id": str(p.id), "name": p.name, "pay_group_id": str(p.pay_group_id), "pay_group": g.name, "currency": g.currency,
            "decimals": decimals(g), "department_id": str(p.department_id) if p.department_id else None,
            "unit": p.department.name if p.department else None, "grade_id": str(p.grade_id) if p.grade_id else None,
            "level": p.grade_level, "index": p.grade_index, "index_value": p.grade_index_value,
            "base_salary": p.base_salary, "basic": p.basic, "is_active": p.is_active,
            "items": [{"item_id": str(i.item_id), "name": i.item.name, "kind": i.item.kind, "method": i.method,
                       "amount": i.amount, "rate": i.rate} for i in p.items]}
    if people is not None:
        data["people"] = people
    return data


def _rate(method: str, text: str) -> str:
    if method == "fixed":
        return "0"
    try:
        rate = Decimal(text.replace(",", "."))
    except InvalidOperation:
        raise problem(422, "invalid", "rate") from None
    if not (Decimal(0) < rate <= Decimal(1)):
        raise problem(422, "invalid", "rate")
    return format(rate.normalize(), "f")


def _apply(db: Session, person: Person, p: Position, data: PositionIn) -> None:
    g = get_group(db, person, data.pay_group_id)
    if data.department_id and db.scalar(select(Department.id).where(Department.id == data.department_id,
                                                                    Department.org_id == person.org_id)) is None:
        raise problem(404, "not_found", "department_id")
    clash = db.scalar(select(Position.id).where(Position.org_id == person.org_id, Position.name == data.name,
                                                Position.department_id == data.department_id))
    if clash and clash != p.id:
        raise problem(409, "name_taken", "name")
    grade = None
    if data.grade_id is not None:
        grade = db.scalar(select(Grade).where(Grade.id == data.grade_id, Grade.org_id == person.org_id))
        if grade is None or grade.pay_group_id != g.id:
            raise problem(422, "grade_not_in_group", "grade_id")
    elif (data.index is None) != (data.index_value is None):
        raise problem(422, "index_and_value", "index")
    components = {i.id: i for i in db.scalars(select(PayItem).where(PayItem.pay_group_id == g.id))}
    p.name, p.pay_group_id, p.pay_group, p.department_id = data.name, g.id, g, data.department_id
    p.grade_id, p.grade = (grade.id, grade) if grade else (None, None)
    if grade:  # the scale decides
        p.level, p.index, p.index_value = None, None, None
    else:
        p.level, p.index, p.index_value = clean(data.level), data.index, data.index_value
    p.base_salary, p.is_active = data.base_salary, data.is_active
    wanted = {}
    for item in data.items:
        component = components.get(item.item_id)
        if component is None:
            raise problem(404, "not_found", "items")
        if component.kind == "earning" and item.method == "percent_gross":
            raise problem(422, "earning_on_gross", "items")
        wanted[item.item_id] = (item.method, item.amount if item.method == "fixed" else 0, _rate(item.method, item.rate))
    have = {pi.item_id: pi for pi in p.items}
    for item_id, pi in have.items():
        if item_id not in wanted:
            p.items.remove(pi)
    for item_id, (method, amount, rate) in wanted.items():
        pi = have.get(item_id)
        if pi is None:
            pi = PositionItem(org_id=person.org_id, item_id=item_id, item=components[item_id])
            p.items.append(pi)
        pi.method, pi.amount, pi.rate = method, amount, rate


@router.get("/positions")
def list_positions(pay_group_id: uuid.UUID | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    query = select(Position).where(Position.org_id == person.org_id)
    if pay_group_id:
        query = query.where(Position.pay_group_id == pay_group_id)
    rows = db.scalars(query.order_by(Position.name)).all()
    return [position_out(p) for p in rows]


@router.post("/positions", status_code=201)
def create_position(data: PositionIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = Position(org_id=person.org_id)
    _apply(db, person, p, data)
    db.add(p)
    db.commit()
    return position_out(p)


def _position(db: Session, person: Person, position_id: uuid.UUID) -> Position:
    p = db.scalar(select(Position).where(Position.id == position_id, Position.org_id == person.org_id))
    if p is None:
        raise problem(404, "not_found", "position_id")
    return p


@router.put("/positions/{position_id}")
def update_position(position_id: uuid.UUID, data: PositionIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """New values apply to draft payrolls when they are updated. Salaries already on contracts stay as they are."""
    p = _position(db, person, position_id)
    _apply(db, person, p, data)
    db.commit()
    return position_out(p)


# ---------- charges recorded before the pay run ----------

class ChargeIn(BaseModel):
    employee_id: uuid.UUID
    item_id: uuid.UUID
    start_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    end_month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")  # empty: that month only
    amount: int = Field(gt=0, le=2_000_000_000)
    note: str | None = Field(default=None, max_length=200)


def charge_out(c: EmployeeCharge, g: PayGroup | None) -> dict:
    return {"id": str(c.id), "employee_id": str(c.employee_id), "employee": c.employee.full_name, "item_id": str(c.item_id),
            "component": c.item.name, "kind": c.item.kind, "start_month": c.start_month.strftime("%Y-%m"),
            "end_month": c.end_month.strftime("%Y-%m") if c.end_month else None, "amount": c.amount, "note": c.note,
            "currency": g.currency if g else "RWF", "decimals": decimals(g) if g else 0, "user_name": c.user_name}


def _closed_months(db: Session, g: PayGroup, first: date, last: date) -> bool:
    """An approved payroll of the group already took the charges of one of these months."""
    runs = db.scalars(select(PayrollRun).where(PayrollRun.pay_group_id == g.id, PayrollRun.status != "draft",
                                               PayrollRun.period_end >= first)).all()
    return any(first <= r.period_end.replace(day=1) <= last for r in runs)


@router.get("/charges")
def list_charges(month: str | None = None, employee_id: uuid.UUID | None = None, person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    """Charges that fall in this month (default: this month)."""
    m = parse_month(month) if month else today().replace(day=1)
    query = select(EmployeeCharge).where(
        EmployeeCharge.org_id == person.org_id, EmployeeCharge.start_month <= m,
        or_(EmployeeCharge.end_month.is_(None) & (EmployeeCharge.start_month == m), EmployeeCharge.end_month >= m))
    if employee_id:
        query = query.where(EmployeeCharge.employee_id == employee_id)
    rows = db.scalars(query.order_by(EmployeeCharge.created_at.desc())).all()
    return {"month": m.strftime("%Y-%m"), "charges": [charge_out(c, group_of(db, c.employee)) for c in rows]}


@router.post("/charges", status_code=201)
def add_charge(data: ChargeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    e = get_employee(db, person, data.employee_id)
    g = group_of(db, e)
    item = db.scalar(select(PayItem).where(PayItem.id == data.item_id, PayItem.org_id == person.org_id))
    if item is None or g is None or item.pay_group_id != g.id:
        raise problem(422, "component_not_in_group", "item_id")  # each pay group has its own components
    first = parse_month(data.start_month)
    last = parse_month(data.end_month) if data.end_month else None
    if last is not None and last < first:
        raise problem(422, "dates_in_order", "end_month")
    if _closed_months(db, g, first, last or first):
        raise problem(409, "payroll_approved", "start_month")
    c = EmployeeCharge(org_id=person.org_id, employee_id=e.id, employee=e, item_id=item.id, item=item, start_month=first,
                       end_month=last, amount=data.amount, note=clean(data.note), user_name=who(person))
    db.add(c)
    db.commit()
    return charge_out(c, g)


@router.delete("/charges/{charge_id}", status_code=204)
def delete_charge(charge_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = db.scalar(select(EmployeeCharge).where(EmployeeCharge.id == charge_id, EmployeeCharge.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found")
    g = group_of(db, c.employee)
    if g is not None and _closed_months(db, g, c.start_month, c.end_month or c.start_month):
        raise problem(409, "payroll_approved")  # an approved payslip used it
    db.delete(c)
    db.commit()


# ---------- salary scale ----------

class GradeIn(BaseModel):
    level: str = Field(min_length=1, max_length=20)
    index: int = Field(ge=1, le=1_000_000)
    index_value: int | None = Field(default=None, ge=1, le=1_000_000_000)  # empty: the pay group's
    is_active: bool = True

    @field_validator("level")
    @classmethod
    def _level(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def grade_out(gr: Grade, positions: int = 0) -> dict:
    return {"id": str(gr.id), "pay_group_id": str(gr.pay_group_id), "level": gr.level, "index": gr.index,
            "index_value": gr.index_value, "value": gr.value, "basic": gr.basic, "is_active": gr.is_active,
            "positions": positions}


def _grade_apply(db: Session, gr: Grade, data: GradeIn) -> None:
    clash = db.scalar(select(Grade.id).where(Grade.pay_group_id == gr.pay_group_id, Grade.level == data.level))
    if clash and clash != gr.id:
        raise problem(409, "name_taken", "level")
    gr.level, gr.index, gr.index_value, gr.is_active = data.level, data.index, data.index_value, data.is_active


@router.get("/payroll/groups/{group_id}/grades")
def list_grades(group_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = get_group(db, person, group_id)
    rows = db.scalars(select(Grade).where(Grade.pay_group_id == g.id)).all()
    used: dict = {}
    for gid in db.scalars(select(Position.grade_id).where(Position.pay_group_id == g.id, Position.grade_id.is_not(None))):
        used[gid] = used.get(gid, 0) + 1
    rows = sorted(rows, key=lambda gr: (gr.index, gr.level))
    return [grade_out(gr, used.get(gr.id, 0)) for gr in rows]


@router.post("/payroll/groups/{group_id}/grades", status_code=201)
def create_grade(group_id: uuid.UUID, data: GradeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = get_group(db, person, group_id)
    gr = Grade(org_id=person.org_id, pay_group_id=g.id, pay_group=g)
    _grade_apply(db, gr, data)
    db.add(gr)
    db.commit()
    return grade_out(gr)


@router.put("/grades/{grade_id}")
def update_grade(grade_id: uuid.UUID, data: GradeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Positions on this level follow it in draft payrolls when they are updated; approved payslips stay."""
    gr = db.scalar(select(Grade).where(Grade.id == grade_id, Grade.org_id == person.org_id))
    if gr is None:
        raise problem(404, "not_found")
    _grade_apply(db, gr, data)
    db.commit()
    return grade_out(gr)
