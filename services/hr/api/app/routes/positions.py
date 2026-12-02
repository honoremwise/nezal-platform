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
from ..models import CompanyScale, Department, EmployeeCharge, PayGroup, PayItem, PayrollRun, Position, PositionItem, ScaleValue
from ..payroll import (COUNTRIES, company_scale, company_scales, find_level, follow_scale, index_value_of, level_salary,
                       salary_scales)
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
    department_id: uuid.UUID | None = None  # the unit: required (its head agrees to moves into the position)
    # A level of a platform salary scale: its index x the company's index value for the scale is the basic pay.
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
    if data.department_id is None:
        raise problem(422, "department_required", "department_id")  # every position belongs to a department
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
        mine = company_scale(db, person.org_id, data.scale_id)
        if mine is None and salary_scales(g.country) is None:
            raise problem(503, "scales_unavailable")
        if mine is not None and mine.country != g.country:
            raise problem(422, "level_not_in_scale", "scale_id")  # a scale of another country
        found = find_level(db, person.org_id, g.country, data.scale_id, data.level)
        if found is None:
            raise problem(422, "level_not_in_scale", "level")
        if not found[0]["is_active"] and data.scale_id != p.scale_id:
            raise problem(422, "level_not_in_scale", "scale_id")
        own = ScaleValue.of(db, person.org_id)
        salary = level_salary(own, data.scale_id, data.level, int(found[1]["index"]))
        if salary is None:
            raise problem(422, "no_index_value", "level")  # set the company's index value for this scale first
    components = {i.id: i for i in db.scalars(select(PayItem).where(PayItem.pay_group_id == g.id))}
    p.name, p.pay_group_id, p.pay_group, p.department_id = data.name, g.id, g, data.department_id
    if found:
        scale, lv = found
        p.scale_id, p.scale_name, p.level = scale["id"], scale["name"][:120], lv["level"]
        p.index, p.index_value, p.scale_salary = int(lv["index"]), index_value_of(own, scale["id"]), salary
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
    if sum(follow_scale(p, own) for p in rows):  # the platform changed an index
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


# ---------- salary scales (kept by Nezal super admins, and the company's own) ----------

@router.get("/salary-scales")
def list_salary_scales(country: Literal["RW", "US"] = "RW", person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The salary scales of a country with their levels (Nezal's, then the company's own), and what this company
    pays: its index value on each scale and the pay each level gets (index x index value). When Nezal cannot be
    reached, the company's own scales are still listed."""
    platform = salary_scales(country)
    mine = company_scales(db, person.org_id, country)
    if platform is None and not mine:
        raise problem(503, "scales_unavailable")
    scales = (platform or []) + mine
    own = ScaleValue.of(db, person.org_id)
    used: dict[str, int] = {}
    for sid in db.scalars(select(Position.scale_id).where(Position.org_id == person.org_id, Position.scale_id.is_not(None))):
        used[sid] = used.get(sid, 0) + 1
    return {"country": country, "currency": COUNTRIES[country]["currency"], "decimals": COUNTRIES[country]["decimals"],
            "platform_unavailable": platform is None,
            "scales": [scale_out(s, own, used.get(s["id"], 0)) for s in scales
                       if s["is_active"] or s["id"] in used or s.get("own")]}


def scale_out(s: dict, own: dict[str, dict], positions: int = 0) -> dict:
    """A scale with this company's index value and each level's monthly salary, index x index value (None: no
    index value yet, so the level cannot be used)."""
    levels = [{"level": lv["level"], "index": lv["index"], "salary": level_salary(own, s["id"], lv["level"], lv["index"])}
              for lv in s["levels"]]
    out = {k: v for k, v in s.items() if k != "index_value"}  # the platform's suggestion is not used
    return {**out, "own": bool(s.get("own")), "index_value": index_value_of(own, s["id"]), "levels": levels,
            "positions": positions}


class ScaleValueIn(BaseModel):
    # The company's index value on the scale: pay of one index point, in the smallest currency unit. Empty: none.
    index_value: int | None = Field(default=None, gt=0, le=100_000_000)


@router.put("/salary-scales/{scale_id}/value")
def set_scale_value(scale_id: str, data: ScaleValueIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """What this company pays on a scale: its index value; each level pays index x value. Its positions, and the
    people who follow their level salary (or have their own index value), follow at once; draft payrolls when
    they are updated; approved payslips stay."""
    found = None
    mine = company_scale(db, person.org_id, scale_id)
    if mine is not None:
        found = mine.as_dict()
    for country in COUNTRIES if found is None else ():
        for s in salary_scales(country) or []:
            if s["id"] == scale_id:
                found = s
    if found is None:
        if all(salary_scales(c) is None for c in COUNTRIES):
            raise problem(503, "scales_unavailable")
        raise problem(404, "not_found")
    row = db.scalar(select(ScaleValue).where(ScaleValue.org_id == person.org_id, ScaleValue.scale_id == scale_id))
    if data.index_value is None:
        if row is not None:
            if db.scalar(select(Position.id).where(Position.org_id == person.org_id, Position.scale_id == scale_id).limit(1)):
                raise problem(409, "scale_in_use", "index_value")  # its positions need a value
            db.delete(row)
    else:
        if row is None:
            row = ScaleValue(org_id=person.org_id, scale_id=scale_id)
            db.add(row)
        row.index_value, row.level_salaries, row.user_name = data.index_value, {}, who(person)
    db.flush()
    own = ScaleValue.of(db, person.org_id)
    for p in db.scalars(select(Position).where(Position.org_id == person.org_id, Position.scale_id == scale_id)):
        follow_scale(p, own)
    db.commit()
    return scale_out(found, own)


# ---------- the company's own salary scales ----------

class OwnLevelIn(BaseModel):
    level: str = Field(min_length=1, max_length=20)
    index: int = Field(gt=0, le=1_000_000)


class CompanyScaleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    country: Literal["RW", "US"] = "RW"
    is_active: bool = True
    levels: list[OwnLevelIn] = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _company_scale(db: Session, person: Person, scale_id: uuid.UUID) -> CompanyScale:
    row = db.scalar(select(CompanyScale).where(CompanyScale.id == scale_id, CompanyScale.org_id == person.org_id))
    if row is None:
        raise problem(404, "not_found")
    return row


def _fill(db: Session, person: Person, row: CompanyScale, data: CompanyScaleIn) -> None:
    levels = [{"level": lv.level.strip(), "index": lv.index} for lv in data.levels]
    names = [lv["level"] for lv in levels]
    if any(not n for n in names) or len(set(names)) != len(names):
        raise problem(422, "level_twice", "levels")
    clash = db.scalar(select(CompanyScale.id).where(CompanyScale.org_id == person.org_id, CompanyScale.country == data.country,
                                                    CompanyScale.name == data.name))
    if clash and clash != row.id:
        raise problem(409, "name_taken", "name")
    if row.id is not None:
        used = db.scalars(select(Position).where(Position.org_id == person.org_id, Position.scale_id == str(row.id))).all()
        if used and data.country != row.country:
            raise problem(409, "scale_in_use", "country")
        gone = {p.level for p in used} - set(names)
        if gone:
            raise problem(409, "level_in_use", "levels")  # positions still use these levels
    row.name, row.country, row.is_active, row.levels, row.user_name = data.name, data.country, data.is_active, levels, who(person)


@router.post("/company-scales", status_code=201)
def add_company_scale(data: CompanyScaleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """A salary scale for this company only: its levels and their index. Set its index value on the same page."""
    row = CompanyScale(org_id=person.org_id)
    _fill(db, person, row, data)
    db.add(row)
    db.commit()
    return scale_out(row.as_dict(), ScaleValue.of(db, person.org_id))


@router.put("/company-scales/{scale_id}")
def update_company_scale(scale_id: uuid.UUID, data: CompanyScaleIn, person: Person = Depends(manager),
                         db: Session = Depends(tenant_db)):
    """New levels or indexes: positions on the scale, and their people, follow at once; draft payrolls when they
    are updated; approved payslips stay. A level that positions use cannot be removed."""
    row = _company_scale(db, person, scale_id)
    _fill(db, person, row, data)
    db.flush()
    own = ScaleValue.of(db, person.org_id)
    for p in db.scalars(select(Position).where(Position.org_id == person.org_id, Position.scale_id == str(row.id))):
        follow_scale(p, own)
    db.commit()
    return scale_out(row.as_dict(), own)


@router.delete("/company-scales/{scale_id}", status_code=204)
def delete_company_scale(scale_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Only a scale no position uses; otherwise switch it off (is_active false) to stop new positions picking it."""
    row = _company_scale(db, person, scale_id)
    if db.scalar(select(Position.id).where(Position.org_id == person.org_id, Position.scale_id == str(row.id)).limit(1)):
        raise problem(409, "scale_in_use")
    value = db.scalar(select(ScaleValue).where(ScaleValue.org_id == person.org_id, ScaleValue.scale_id == str(row.id)))
    if value is not None:
        db.delete(value)
    db.delete(row)
    db.commit()
