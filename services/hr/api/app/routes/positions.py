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
from ..models import Department, EmployeeCharge, PayGroup, PayItem, PayrollRun, Position, PositionItem, ScaleValue
from ..payroll import COUNTRIES, follow_scale, index_value_of, level_salary, salary_scales, scale_level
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
    # A level of a platform salary scale: its index and the scale's index value make the basic pay.
    scale_id: str | None = Field(default=None, max_length=36)
    level: str | None = Field(default=None, max_length=20)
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
            "unit": p.department.name if p.department else None, "scale_id": p.scale_id, "scale_name": p.scale_name,
            "level": p.level if p.scale_id else None, "index": p.index if p.scale_id else None,
            "index_value": p.index_value if p.scale_id else None, "scale_salary": p.scale_salary if p.scale_id else None,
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
    found = None
    if data.scale_id:
        if not data.level:
            raise problem(422, "required", "level")
        if salary_scales(g.country) is None:
            raise problem(503, "scales_unavailable")
        found = scale_level(g.country, data.scale_id, data.level)
        if found is None:
            raise problem(422, "level_not_in_scale", "level")
        if not found[0]["is_active"] and data.scale_id != p.scale_id:
            raise problem(422, "level_not_in_scale", "scale_id")
        own = ScaleValue.of(db, person.org_id)
        value = index_value_of(found[0], own)
        salary = level_salary(own, data.scale_id, data.level)
        if value is None and salary is None:
            raise problem(422, "no_index_value", "level")  # set the company's salary for this level first
    components = {i.id: i for i in db.scalars(select(PayItem).where(PayItem.pay_group_id == g.id))}
    p.name, p.pay_group_id, p.pay_group, p.department_id = data.name, g.id, g, data.department_id
    if found:
        scale, lv = found
        p.scale_id, p.scale_name, p.level = scale["id"], scale["name"][:120], lv["level"]
        p.index, p.index_value, p.scale_salary = int(lv["index"]), value, salary
    else:
        p.scale_id, p.scale_name, p.level, p.index, p.index_value, p.scale_salary = None, None, None, None, None, None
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
    own = ScaleValue.of(db, person.org_id)
    if sum(follow_scale(p, own) for p in rows):  # the platform changed an index or an index value
        db.commit()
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


# ---------- salary scales (kept by Nezal super admins) ----------

@router.get("/salary-scales")
def list_salary_scales(country: Literal["RW", "US"] = "RW", person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The salary scales of a country with their levels, and what this company pays: its planned salary for each
    level, its index value, and the pay each level gets (the planned salary, else index x index value)."""
    scales = salary_scales(country)
    if scales is None:
        raise problem(503, "scales_unavailable")
    own = ScaleValue.of(db, person.org_id)
    used: dict[str, int] = {}
    for sid in db.scalars(select(Position.scale_id).where(Position.org_id == person.org_id, Position.scale_id.is_not(None))):
        used[sid] = used.get(sid, 0) + 1
    return {"country": country, "currency": COUNTRIES[country]["currency"], "decimals": COUNTRIES[country]["decimals"],
            "scales": [scale_out(s, own, used.get(s["id"], 0)) for s in scales if s["is_active"] or s["id"] in used]}


def scale_out(s: dict, own: dict[str, dict], positions: int = 0) -> dict:
    value = index_value_of(s, own)
    mine = own.get(s["id"]) or {}
    levels = []
    for lv in s["levels"]:
        planned = level_salary(own, s["id"], lv["level"])
        levels.append({**lv, "planned_salary": planned, "from_index": lv["index"] * value if value else None,
                       "salary": planned or (lv["index"] * value if value else None)})
    return {**s, "levels": levels, "suggested_value": s.get("index_value"), "own_value": mine.get("value"),
            "index_value": value, "positions": positions}


class ScaleValueIn(BaseModel):
    index_value: int | None = Field(default=None, ge=1, le=1_000_000_000)  # empty: the platform's suggestion
    # The company's planned monthly salary per level; a level left out or empty uses index x index value.
    level_salaries: dict[str, int | None] = Field(default_factory=dict)


@router.put("/salary-scales/{scale_id}/value")
def set_scale_value(scale_id: str, data: ScaleValueIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """What this company pays on a scale: a planned salary for each level, and/or an index value. Its positions
    follow at once; draft payrolls follow when they are updated, approved payslips keep their amounts."""
    found = None
    for country in COUNTRIES:
        for s in salary_scales(country) or []:
            if s["id"] == scale_id:
                found = s
    if found is None:
        if all(salary_scales(c) is None for c in COUNTRIES):
            raise problem(503, "scales_unavailable")
        raise problem(404, "not_found")
    known = {lv["level"] for lv in found["levels"]}
    salaries = {}
    for level, amount in data.level_salaries.items():
        if level not in known:
            raise problem(422, "level_not_in_scale", "level_salaries")
        if amount is not None:
            if amount < 1 or amount > 2_000_000_000:
                raise problem(422, "invalid", f"level_salaries.{level}")
            salaries[level] = amount
    row = db.scalar(select(ScaleValue).where(ScaleValue.org_id == person.org_id, ScaleValue.scale_id == scale_id))
    if data.index_value is None and not salaries:
        if row is not None:
            db.delete(row)
    else:
        if row is None:
            row = ScaleValue(org_id=person.org_id, scale_id=scale_id)
            db.add(row)
        row.index_value, row.level_salaries, row.user_name = data.index_value, salaries, who(person)
    db.flush()
    own = ScaleValue.of(db, person.org_id)
    for p in db.scalars(select(Position).where(Position.org_id == person.org_id, Position.scale_id == scale_id)):
        follow_scale(p, own)
    db.commit()
    return scale_out(found, own)
