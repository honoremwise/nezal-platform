"""Payroll by pay group (Rwanda monthly, USA weekly/biweekly/semimonthly/monthly...): draft from contracts
and overtime, adjust allowances, deductions and hours, approve, mark paid. Payslips for staff, the
declaration figures for each country and the payment list. Overtime is recorded by hand."""

import calendar
import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import extract, func, or_, select
from sqlalchemy.orm import Session

import re

from .. import checklists
from ..auth import Person, current_person, manager
from ..models import Business, Employee, EmployeeCharge, Overtime, PayGroup, PayItem, PayrollRun, Payslip, Position, PositionItem, ScaleValue, monthly_salary, utcnow
from ..payroll import COUNTRIES, PERIODS_PER_YEAR, W4, follow_scale, items_for, rates_for, rwf, work_out, work_out_us
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import current_contract, get_employee
from .office import _csv
from .timesheets import hours_for, waiting_in

router = APIRouter(prefix="/api")

TOTALS = ("basic", "transport", "housing", "other_allowances", "overtime_pay", "gross", "paye", "pension_ee", "pension_er",
          "maternity_ee", "maternity_er", "hazards_er", "cbhi", "other_deductions", "taxes_ee", "taxes_er", "net",
          "employer_cost")


# ---------- pay groups ----------

def decimals(group: PayGroup) -> int:
    return COUNTRIES[group.country]["decimals"]


def group_out(g: PayGroup, employees: int | None = None) -> dict:
    data = {"id": str(g.id), "name": g.name, "country": g.country, "currency": g.currency, "decimals": decimals(g),
            "frequency": g.frequency, "anchor": g.anchor.isoformat() if g.anchor else None, "weekly_hours": g.weekly_hours,
            "overtime_multiplier": g.overtime_multiplier, "is_active": g.is_active}
    if employees is not None:
        data["employees"] = employees
    return data


def default_group(db: Session, org_id) -> PayGroup | None:
    """The business's first pay group: it pays everyone not given another one."""
    return db.scalar(select(PayGroup).where(PayGroup.org_id == org_id).order_by(PayGroup.created_at, PayGroup.id).limit(1))


def group_of(db: Session, e: Employee) -> PayGroup | None:
    return e.pay_group or default_group(db, e.org_id)


def get_group(db: Session, person: Person, group_id: uuid.UUID) -> PayGroup:
    g = db.scalar(select(PayGroup).where(PayGroup.id == group_id, PayGroup.org_id == person.org_id))
    if g is None:
        raise problem(404, "not_found", "pay_group_id")
    return g


class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    country: Literal["RW", "US"]
    frequency: Literal["monthly", "semimonthly", "biweekly", "weekly"] = "monthly"
    anchor: date | None = None
    weekly_hours: int = Field(default=40, ge=1, le=84)
    overtime_multiplier: str = Field(default="1.5", max_length=6)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _apply_group(db: Session, person: Person, g: PayGroup, data: GroupIn) -> None:
    if data.frequency not in COUNTRIES[data.country]["frequencies"]:
        raise problem(422, "frequency_not_allowed", "frequency")
    if data.frequency in ("weekly", "biweekly") and data.anchor is None:
        raise problem(422, "anchor_required", "anchor")
    try:
        multiplier = Decimal(data.overtime_multiplier.replace(",", "."))
    except InvalidOperation:
        raise problem(422, "invalid", "overtime_multiplier") from None
    if not (Decimal(1) <= multiplier <= Decimal(4)):
        raise problem(422, "invalid", "overtime_multiplier")
    clash = db.scalar(select(PayGroup.id).where(PayGroup.org_id == person.org_id, func.lower(PayGroup.name) == data.name.lower()))
    if clash and clash != g.id:
        raise problem(409, "name_taken", "name")
    if g.id is not None and g.country != data.country and db.scalar(select(PayrollRun.id).where(PayrollRun.pay_group_id == g.id).limit(1)):
        raise problem(409, "group_has_payrolls", "country")  # its payslips were made with the old country's rules
    g.name, g.country, g.currency, g.frequency = data.name, data.country, COUNTRIES[data.country]["currency"], data.frequency
    g.anchor = data.anchor if data.frequency in ("weekly", "biweekly") else None
    g.weekly_hours, g.overtime_multiplier, g.is_active = data.weekly_hours, format(multiplier.normalize(), "f"), data.is_active


@router.get("/payroll/groups")
def list_groups(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    groups = db.scalars(select(PayGroup).where(PayGroup.org_id == person.org_id).order_by(PayGroup.created_at, PayGroup.id)).all()
    first = groups[0].id if groups else None
    counts: dict = {}
    for group_id, n in db.execute(select(Employee.pay_group_id, func.count()).where(
            Employee.org_id == person.org_id, Employee.status == "active").group_by(Employee.pay_group_id)).all():
        key = group_id or first  # no group: the first one pays them
        counts[key] = counts.get(key, 0) + n
    return [group_out(g, int(counts.get(g.id, 0))) for g in groups]


@router.post("/payroll/groups", status_code=201)
def create_group(data: GroupIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = PayGroup(org_id=person.org_id)
    _apply_group(db, person, g, data)
    db.add(g)
    db.commit()
    return group_out(g, 0)


@router.put("/payroll/groups/{group_id}")
def update_group(group_id: uuid.UUID, data: GroupIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = get_group(db, person, group_id)
    _apply_group(db, person, g, data)
    db.commit()
    return group_out(g)


# ---------- pay periods ----------

def period_for(g: PayGroup, start: date) -> date:
    """The last day of the period starting on this day, or raise if no period starts then."""
    if g.frequency == "monthly":
        if start.day != 1:
            raise problem(422, "bad_period", "period_start")
        return start.replace(day=calendar.monthrange(start.year, start.month)[1])
    if g.frequency == "semimonthly":
        if start.day == 1:
            return start.replace(day=15)
        if start.day == 16:
            return start.replace(day=calendar.monthrange(start.year, start.month)[1])
        raise problem(422, "bad_period", "period_start")
    step = 7 if g.frequency == "weekly" else 14
    if (start - g.anchor).days % step:
        raise problem(422, "bad_period", "period_start")
    return start + timedelta(days=step - 1)


def periods_of(g: PayGroup, around: date, count: int = 6) -> list[dict]:
    """Recent periods (newest first) up to the one containing this day, to choose from."""
    out, start = [], None
    if g.frequency == "monthly":
        start = around.replace(day=1)
    elif g.frequency == "semimonthly":
        start = around.replace(day=1 if around.day <= 15 else 16)
    else:
        step = 7 if g.frequency == "weekly" else 14
        start = around - timedelta(days=(around - g.anchor).days % step)
    while len(out) < count:
        end = period_for(g, start)
        out.append({"start": start.isoformat(), "end": end.isoformat()})
        if g.frequency == "monthly":
            start = (start - timedelta(days=1)).replace(day=1)
        elif g.frequency == "semimonthly":
            start = start.replace(day=1) if start.day == 16 else (start - timedelta(days=1)).replace(day=16)
        else:
            start -= timedelta(days=7 if g.frequency == "weekly" else 14)
    return out


@router.get("/payroll/groups/{group_id}/periods")
def group_periods(group_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return periods_of(get_group(db, person, group_id), today())


# ---------- payslips ----------

def parse_month(text: str) -> date:
    try:
        year, month = (int(x) for x in text.split("-"))
        return date(year, month, 1)
    except (ValueError, TypeError):
        raise problem(422, "bad_month", "month") from None


def slip_out(s: Payslip) -> dict:
    run, g = s.run, s.run.pay_group
    data = {k: getattr(s, k) for k in TOTALS}
    data.update({"id": str(s.id), "run_id": str(s.run_id), "month": run.period_start.strftime("%Y-%m"),
                 "period_start": run.period_start.isoformat(), "period_end": run.period_end.isoformat(),
                 "status": run.status, "country": g.country, "currency": g.currency, "decimals": decimals(g),
                 "pay_group": g.name, "employee_id": str(s.employee_id), "employee": s.employee_name, "code": s.employee_code,
                 "job_title": s.job_title, "days_paid": s.days_paid, "days_in_month": s.days_in_month,
                 "contract_salary": s.contract_salary, "pay_basis": s.pay_basis, "hourly_rate": s.hourly_rate,
                 "regular_hours": s.regular_hours / 100, "overtime_hours": s.overtime_hours / 100,
                 "deduction_note": s.deduction_note, "lines": s.lines, "rates": s.rates,
                 "deductions_all": sum(line["amount"] for line in s.lines or [] if line["kind"] == "deduction"),
                 "withheld": withheld(s), "partial_net": s.net + withheld(s),
                 "position": s.position_name, "level": s.level, "grade_index": s.grade_index, "index_value": s.index_value,
                 "unit": s.unit})
    return data


def withheld(s: Payslip) -> int:
    """Taken from net pay after the contributions: loans, advances, other withholdings."""
    return sum(line["amount"] for line in s.lines or [] if line["kind"] == "deduction" and line.get("stage") == "withholding")


def run_out(run: PayrollRun, with_slips: bool = True) -> dict:
    line_totals: dict[str, int] = {}
    for s in run.slips:
        for line in s.lines or []:
            key = line["code"]
            line_totals[key] = line_totals.get(key, 0) + line["amount"]
            if "base" in line:
                line_totals[key + ":base"] = line_totals.get(key + ":base", 0) + line["base"]
    data = {"id": str(run.id), "month": run.period_start.strftime("%Y-%m"), "period_start": run.period_start.isoformat(),
            "period_end": run.period_end.isoformat(), "pay_group": group_out(run.pay_group), "status": run.status,
            "user_name": run.user_name, "approved_by": run.approved_by,
            "approved_at": run.approved_at.isoformat() if run.approved_at else None,
            "paid_at": run.paid_at.isoformat() if run.paid_at else None, "employees": len(run.slips),
            "totals": {**{k: sum(getattr(s, k) for s in run.slips) for k in TOTALS},
                       "deductions_all": sum(line["amount"] for s in run.slips for line in s.lines or [] if line["kind"] == "deduction")},
            "line_totals": line_totals, "approvals": run.approvals or [],
            "made_automatically": run.prepared_by_id == SYSTEM}
    if with_slips:
        data["slips"] = [slip_out(s) for s in run.slips]
    return data


def year_to_date(db: Session, s: Payslip) -> int:
    """Wages already paid to this person in the calendar year of this period's pay date (approved periods)."""
    run = s.run
    return int(db.scalar(select(func.coalesce(func.sum(Payslip.gross), 0)).join(PayrollRun).where(
        Payslip.employee_id == s.employee_id, PayrollRun.status != "draft", PayrollRun.id != run.id,
        extract("year", PayrollRun.period_end) == run.period_end.year, PayrollRun.period_end < run.period_start)) or 0)


def _as_dict(i: PayItem) -> dict:
    return {"id": str(i.id), "name": i.name, "kind": i.kind, "method": i.method, "amount": i.amount, "rate": i.rate,
            "taxable": i.taxable, "pre_tax": i.pre_tax, "social_base": i.social_base, "deduction_type": i.deduction_type,
            "applies_to": i.applies_to, "order": i.position}


def item_dicts(db: Session, g: PayGroup) -> list[dict]:
    """The pay group's active salary components."""
    rows = db.scalars(select(PayItem).where(PayItem.pay_group_id == g.id, PayItem.is_active.is_(True))
                      .order_by(PayItem.position, PayItem.created_at)).all()
    return [_as_dict(i) for i in rows]


def takes_monthly_charges(g: PayGroup, run: PayrollRun) -> bool:
    """Charges are recorded by month: in groups paid more often, the first period ending in the month takes them."""
    if g.frequency == "monthly":
        return True
    if g.frequency == "semimonthly":
        return run.period_end.day == 15
    return run.period_end.day <= (7 if g.frequency == "weekly" else 14)


def slip_items(db: Session, s: Payslip, group_items: list[dict]) -> list[dict]:
    """The components for this person: everyone's, their position's values, then their recorded charges."""
    chosen = {i["id"]: dict(i) for i in group_items if i["applies_to"] == "everyone"}
    by_id = {i["id"]: i for i in group_items}
    if s.position_id:
        for pi in db.scalars(select(PositionItem).where(PositionItem.position_id == s.position_id)):
            base = by_id.get(str(pi.item_id))
            if base is not None:  # inactive components are left out
                chosen[base["id"]] = {**base, "method": pi.method, "amount": pi.amount, "rate": pi.rate}
    out = sorted(chosen.values(), key=lambda i: i["order"])
    run = s.run
    if takes_monthly_charges(run.pay_group, run):
        month = run.period_end.replace(day=1)
        charges = db.scalars(select(EmployeeCharge).where(
            EmployeeCharge.employee_id == s.employee_id, EmployeeCharge.start_month <= month,
            or_(EmployeeCharge.end_month.is_(None) & (EmployeeCharge.start_month == month), EmployeeCharge.end_month >= month))
            .order_by(EmployeeCharge.created_at)).all()
        for c in charges:
            base = by_id.get(str(c.item_id)) or _as_dict(c.item)
            out.append({**base, "id": f"charge:{c.id}", "method": "fixed", "amount": c.amount, "rate": "0", "note": c.note})
        from .benefits import payroll_items  # benefits the person is in this month

        out.extend(payroll_items(db, s.employee_id, run.pay_group, run.period_start, run.period_end, s.position_id))
    return out


def recompute(db: Session, s: Payslip, items: list[dict] | None = None) -> None:
    run, g, e = s.run, s.run.pay_group, s.employee
    if s.pay_basis == "hourly":
        s.basic = round(s.hourly_rate * s.regular_hours / 100)
    if items is None:
        items = item_dicts(db, g)
    before = s.basic + s.transport + s.housing + s.other_allowances + s.overtime_pay
    extras = items_for(slip_items(db, s, items), s.basic, before, rwf)
    if g.country == "US":
        w4 = W4(e.w4_filing_status or "single", e.w4_step2, e.w4_credits, e.w4_other_income, e.w4_deductions, e.w4_extra)
        pay = work_out_us(s.basic, s.transport, s.housing, s.other_allowances, s.other_deductions, s.rates, s.overtime_pay,
                          periods=PERIODS_PER_YEAR[g.frequency], w4=w4, ytd=year_to_date(db, s), extras=extras)
    else:
        pay = work_out(s.basic, s.transport, s.housing, s.other_allowances, s.other_deductions, s.rates, s.overtime_pay, extras)
    for name in ("gross", "paye", "pension_ee", "pension_er", "maternity_ee", "maternity_er", "hazards_er", "cbhi",
                 "net", "employer_cost", "taxes_ee", "taxes_er", "lines"):
        setattr(s, name, getattr(pay, name))


def members(db: Session, g: PayGroup):
    query = select(Employee).where(Employee.org_id == g.org_id)
    first = default_group(db, g.org_id)
    if first is not None and first.id == g.id:
        query = query.where(or_(Employee.pay_group_id == g.id, Employee.pay_group_id.is_(None)))
    else:
        query = query.where(Employee.pay_group_id == g.id)
    return query


def fill(db: Session, run: PayrollRun) -> list[dict]:
    """Make or update a slip for everyone in the pay group employed in the period with a contract."""
    g = run.pay_group
    first, last = run.period_start, run.period_end
    days = (last - first).days + 1
    periods = PERIODS_PER_YEAR[g.frequency]
    rates = rates_for(last, country=g.country)
    items = item_dicts(db, g)
    have = {s.employee_id: s for s in run.slips}
    previous = db.scalar(select(PayrollRun).where(PayrollRun.pay_group_id == g.id, PayrollRun.period_start < first)
                         .order_by(PayrollRun.period_start.desc()).limit(1))
    before = {s.employee_id: s for s in previous.slips} if previous else {}
    skipped = []
    people = db.scalars(members(db, g).where(Employee.hire_date <= last, or_(Employee.left_on.is_(None), Employee.left_on >= first))
                        .order_by(Employee.first_name, Employee.last_name)).all()
    own_values = ScaleValue.of(db, run.org_id)  # the salary this company pays for each level
    for e in people:
        start, end = max(first, e.hire_date), min(last, e.left_on or last)
        contract = current_contract(db, e.id, end) or current_contract(db, e.id, start)
        if contract is None:
            skipped.append({"id": str(e.id), "name": e.full_name})
            continue
        if contract.kind == "consultant":
            continue  # paid for their services, outside payroll (Payroll → Consultants)
        worked = (end - start).days + 1
        share = Decimal(worked) / Decimal(days)
        s = have.get(e.id)
        new = s is None
        if new:
            last_slip = before.get(e.id)  # allowances usually repeat from one period to the next
            s = Payslip(org_id=run.org_id, employee_id=e.id, employee=e, transport=last_slip.transport if last_slip else 0,
                        housing=last_slip.housing if last_slip else 0,
                        other_allowances=last_slip.other_allowances if last_slip else 0, other_deductions=0)
            run.slips.append(s)
        s.employee_name, s.employee_code, s.job_title = e.full_name, e.code, contract.job_title or e.job_title
        pos = db.get(Position, contract.position_id) if contract.position_id else None
        if pos is not None:
            follow_scale(pos, own_values)
        s.position_id, s.position_name = (pos.id, pos.name) if pos else (None, None)
        on_scale = pos is not None and pos.scale_id and pos.index and not contract.own_salary
        value = (contract.index_value or pos.index_value) if on_scale else None  # their own index value, else the company's
        s.level, s.grade_index, s.index_value = (pos.level, pos.index, value) if pos else (None, None, None)
        unit = (pos.department if pos and pos.department else None) or e.department
        s.unit = unit.name if unit else None
        monthly = monthly_salary(contract, pos)  # own agreed salary, else the level salary as it is now
        s.days_paid, s.days_in_month, s.contract_salary, s.rates = worked, days, monthly, rates
        sheet_overtime = 0  # minutes of overtime from approved timesheets
        if contract.pay_basis == "hourly":
            uses, regular, extra, _ = hours_for(db, e, first, last)
            if uses:  # approved timesheets: their hours, overtime above the weekly hours
                if not e.overtime_eligible:
                    regular, extra = regular + extra, 0
                s.regular_hours, sheet_overtime = round(regular * 100 / 60), extra
            elif new or s.pay_basis != "hourly":
                s.regular_hours = int((Decimal(contract.hours_per_week * 100 * 52) / periods * share).quantize(Decimal(1)))
            s.pay_basis, s.hourly_rate = "hourly", contract.hourly_rate
            hourly = Decimal(contract.hourly_rate)
        else:
            per_period = Decimal(monthly * 12) / periods
            s.pay_basis, s.hourly_rate, s.regular_hours = "salary", 0, 0
            s.basic = int((per_period * share).quantize(Decimal(1)))
            hourly = Decimal(monthly * 12) / (52 * contract.hours_per_week)  # the basic pay of one hour
        hours = 0
        if e.overtime_eligible:
            hours = int(db.scalar(select(func.coalesce(func.sum(Overtime.hours), 0)).where(
                Overtime.employee_id == e.id, Overtime.compensation == "pay", Overtime.day >= first, Overtime.day <= last)) or 0)
        hours += round(sheet_overtime * 100 / 60)
        s.overtime_hours = hours
        s.overtime_pay = int((hourly * hours / 100 * Decimal(g.overtime_multiplier)).quantize(Decimal(1)))
        recompute(db, s, items)
    return skipped


def _run(db: Session, person: Person, run_id: uuid.UUID, lock: bool = False) -> PayrollRun:
    q = select(PayrollRun).where(PayrollRun.id == run_id, PayrollRun.org_id == person.org_id)
    run = db.scalar(q.with_for_update() if lock else q)
    if run is None:
        raise problem(404, "not_found")
    return run


def _draft(run: PayrollRun) -> None:
    if run.status != "draft":
        raise problem(409, "payroll_approved")


def salary_check(db: Session, org_id: uuid.UUID, on: date | None = None) -> list[dict]:
    """People paid less than the salary written in their contract, because the contract follows the level's salary:
    people hired above their level before "own salary" existed. (Paid more than written is normal: the level was
    raised since.) HR confirms each one with a new contract: the agreed salary as the person's own, or the level's."""
    on = on or today()
    own_values = ScaleValue.of(db, org_id)
    out = []
    people = db.scalars(select(Employee).where(Employee.org_id == org_id, or_(Employee.left_on.is_(None), Employee.left_on >= on))
                        .order_by(Employee.first_name, Employee.last_name)).all()
    for e in people:
        c = current_contract(db, e.id, on)
        if c is None or c.kind == "consultant" or c.pay_basis != "salary" or c.own_salary or not c.position_id:
            continue
        pos = db.get(Position, c.position_id)
        if pos is None or not pos.scale_id:
            continue
        follow_scale(pos, own_values)
        paid = monthly_salary(c, pos)
        if c.gross_salary and paid < c.gross_salary:
            out.append({"employee_id": str(e.id), "name": e.full_name, "code": e.code, "position": pos.name,
                        "level": pos.level, "agreed": c.gross_salary, "paid": paid, "since": c.start_date.isoformat(),
                        "difference": paid - c.gross_salary})
    return out


@router.get("/payroll/salary-check")
def check_salaries(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return salary_check(db, person.org_id)


class SalaryFixIn(BaseModel):
    keep: Literal["agreed", "level"]


@router.post("/payroll/salary-check/{employee_id}")
def fix_salary(employee_id: uuid.UUID, data: SalaryFixIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """One click for a flagged person: a new contract from today, the same in every way except the salary: the agreed
    amount as their own ("agreed"), or following the level ("level"). Past months are not changed."""
    from .employees import ContractIn, add_contract

    found = next((x for x in salary_check(db, person.org_id) if x["employee_id"] == str(employee_id)), None)
    if found is None:
        raise problem(404, "not_found")
    c = current_contract(db, employee_id, today())
    fresh = ContractIn(kind=c.kind, job_title=c.job_title, start_date=today(), end_date=c.end_date,
                       probation_end=c.probation_end if c.probation_end and c.probation_end >= today() else None,
                       position_id=c.position_id, pay_basis="salary",
                       gross_salary=found["agreed"] if data.keep == "agreed" else 0, hours_per_week=c.hours_per_week,
                       note=("Agreed salary kept" if data.keep == "agreed" else "Follows the level's salary")
                       + f" (salary check, {today():%d/%m/%Y})")
    add_contract(employee_id, fresh, person, db)
    return salary_check(db, person.org_id)


@router.get("/payroll/rates")
def current_rates(pay_group_id: uuid.UUID | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The rates a payroll paid today would use for this pay group (default: the first), and where they come from."""
    g = get_group(db, person, pay_group_id) if pay_group_id else default_group(db, person.org_id)
    return rates_for(today(), country=g.country if g else "RW")


class RunIn(BaseModel):
    pay_group_id: uuid.UUID | None = None
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")  # monthly pay groups
    period_start: date | None = None


@router.get("/payroll/runs")
def list_runs(pay_group_id: uuid.UUID | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    query = select(PayrollRun).where(PayrollRun.org_id == person.org_id)
    if pay_group_id:
        query = query.where(PayrollRun.pay_group_id == pay_group_id)
    return [run_out(r, with_slips=False) for r in db.scalars(query.order_by(PayrollRun.period_start.desc(), PayrollRun.id))]


# ---------- approval steps: whoever made or changed a payroll never approves it ----------

SYSTEM = "system"  # prepared_by_id of a payroll made automatically
PAYROLL_STEPS = ("payroll", "hr", "owner")


def steps_of(b: Business) -> list[str]:
    return [s for s in PAYROLL_STEPS if s in (b.payroll_steps or [])] or ["hr", "owner"]


def can_take(person: Person, step: str) -> bool:
    if step == "owner":
        return person.role == "owner"  # the CEO / business owner
    if step == "hr":
        return (person.hr_role or person.base_role) == "admin"  # HR managers (and owners, administrators)
    return person.can("pay")  # payroll officers


INITIATE = "initiate"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_INITIATORS, MAX_NAMED_STEPS = 10, 5


def named(b: Business) -> dict | None:
    """The company's payroll approvers by name, if it set them."""
    p = b.payroll_people or {}
    return p if p.get("initiators") or p.get("steps") else None


def run_steps(b: Business) -> list[str]:
    """A payroll's steps: by name ("initiate", then "named:0", "named:1"...) when the company set people, else by role."""
    p = named(b)
    if p is None:
        return steps_of(b)
    return ([INITIATE] if p.get("initiators") else []) + [f"named:{i}" for i in range(len(p.get("steps") or []))]


def people_of(b: Business, step: str) -> list[str]:
    p = named(b) or {}
    if step == INITIATE:
        return list(p.get("initiators") or [])
    if step.startswith("named:"):
        steps = p.get("steps") or []
        i = int(step.split(":")[1])
        return list(steps[i]["emails"]) if i < len(steps) else []
    return []


def step_names(b: Business) -> dict[str, str]:
    """The names of the named steps, for the screens (role steps are named by the screens)."""
    p = named(b) or {}
    return {f"named:{i}": x["name"] for i, x in enumerate(p.get("steps") or [])}


def can_take_run(person: Person, step: str, b: Business) -> bool:
    if step == INITIATE or step.startswith("named:"):
        return person.email.lower() in people_of(b, step)
    return can_take(person, step)


def waiting_for(run: PayrollRun, steps: list[str]) -> str | None:
    done = len(run.approvals or [])
    return steps[done] if run.status == "draft" and done < len(steps) else None


def with_steps(db: Session, person: Person, run: PayrollRun, out: dict) -> dict:
    b = db.get(Business, run.org_id)
    steps = run_steps(b)
    step = waiting_for(run, steps)
    mine = str(person.user_id)
    out.update(steps=steps, step_names=step_names(b), waiting_for=step, prepared_by_me=run.prepared_by_id == mine,
               hours_waiting=waiting_in(db, run) if run.status == "draft" else [],
               # An initiator submits the payroll they checked (or changed); the others never approve their own.
               can_approve=bool(step and run.slips and can_take_run(person, step, b)
                                and (step == INITIATE or run.prepared_by_id != mine)
                                and all(a["user_id"] != mine for a in run.approvals or [])),
               can_send_back=bool(step and step != INITIATE and run.slips and can_take_run(person, step, b)
                                  and run.prepared_by_id != mine))
    return out


def _changed(run: PayrollRun, person: Person | None) -> None:
    """Anything changed: approvals start again, and whoever changed it may not approve it."""
    run.approvals = []
    run.prepared_by_id = str(person.user_id) if person else SYSTEM
    run.user_name = who(person) if person else "Nezal HR (automatic)"  # shown as "made or last changed by"


def _tell_approvers(db: Session, run: PayrollRun, step: str) -> None:
    from .. import notify
    from ..models import HrSession

    b = db.get(Business, run.org_id)
    label = f"{run.pay_group.name} {run.period_start:%B %Y}"
    key = f"payroll-approve:{run.id}:{len(run.approvals or [])}:{run.prepared_by_id}"
    if step == INITIATE or step.startswith("named:"):
        role = "the one who checks and submits it" if step == INITIATE else step_names(b).get(step, "approver")
        title = f"Payroll to check and submit: {label}" if step == INITIATE else f"Payroll to approve: {label}"
        body = (f"The payroll {label} ({len(run.slips)} people) waits for you as {role}.\n"
                f"{'Check it, correct it if needed, and submit it' if step == INITIATE else 'Check and approve it'} here: "
                f"{notify.link(b.slug, f'/payroll/{run.id}')}")
        for email in people_of(b, step):
            notify.bell(db, run.org_id, email, title, body, "payroll_approve", f"{key}:{email}")
            notify.queue(db, run.org_id, email, title, body, "payroll_approve", f"{key}:{email}")
        return
    body = (f"The payroll {label} ({len(run.slips)} people) waits for your approval as "
            f"{'CEO' if step == 'owner' else 'HR manager' if step == 'hr' else 'payroll'}.\n"
            f"Check and approve it here: {notify.link(b.slug, f'/payroll/{run.id}')}")
    if step == "owner":
        notify.bell(db, run.org_id, notify.ROLE_OWNER, f"Payroll to approve: {label}", body, "payroll_approve", key)
        owners = set(db.scalars(select(HrSession.email).where(HrSession.org_id == run.org_id, HrSession.role == "owner")))
        for email in owners:
            notify.queue(db, run.org_id, email, f"Payroll to approve: {label}", body, "payroll_approve", f"{key}:{email.lower()}")
    else:
        notify.queue(db, run.org_id, notify.to_hr(db, run.org_id), f"Payroll to approve: {label}", body, "payroll_approve", key)


def new_run(db: Session, org_id, g: PayGroup, start: date, user_name: str, prepared_by_id: str) -> tuple[PayrollRun, list]:
    run = PayrollRun(org_id=org_id, pay_group_id=g.id, pay_group=g, period_start=start, period_end=period_for(g, start),
                     status="draft", user_name=user_name, prepared_by_id=prepared_by_id, approvals=[])
    db.add(run)
    return run, fill(db, run)


def auto_payroll(db: Session, b: Business, day: date) -> int:
    """From the company's chosen day, this month's payroll of each monthly pay group is made (once), ready for
    HR to check and approve. Part of the daily job."""
    if not b.payroll_auto_day or day.day < b.payroll_auto_day:
        return 0
    start = day.replace(day=1)
    made = 0
    for g in db.scalars(select(PayGroup).where(PayGroup.org_id == b.id, PayGroup.is_active.is_(True), PayGroup.frequency == "monthly")):
        if db.scalar(select(PayrollRun.id).where(PayrollRun.pay_group_id == g.id, PayrollRun.period_start == start)):
            continue
        run, _ = new_run(db, b.id, g, start, "Nezal HR (automatic)", SYSTEM)
        if not run.slips:
            db.expunge(run)
            continue
        db.flush()
        _tell_approvers(db, run, run_steps(b)[0])
        made += 1
    return made


class NamedStepIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    emails: list[str] = Field(min_length=1, max_length=10)


class PayrollPeopleIn(BaseModel):
    initiators: list[str] = Field(default_factory=list, max_length=MAX_INITIATORS)
    steps: list[NamedStepIn] = Field(default_factory=list, max_length=MAX_NAMED_STEPS)


def check_people(data: PayrollPeopleIn | None) -> dict:
    """Named payroll approvers: valid emails, and nobody in two places (the one who submits never approves too)."""
    if data is None or (not data.initiators and not data.steps):
        return {}
    seen: set[str] = set()

    def emails(raw: list[str], where: str) -> list[str]:
        out = []
        for i, e in enumerate(raw):
            e = e.strip().lower()
            if not EMAIL.match(e):
                raise problem(422, "invalid_email", f"{where}.{i}")
            if e in seen:
                raise problem(422, "same_person_twice", f"{where}.{i}")
            seen.add(e)
            out.append(e)
        return out

    initiators = emails(data.initiators, "people.initiators")
    steps = [{"name": s.name.strip()[:60], "emails": emails(s.emails, f"people.steps.{i}.emails")} for i, s in enumerate(data.steps)]
    if not steps:
        raise problem(422, "approver_needed", "people.steps")  # someone other than the initiators approves
    return {"initiators": initiators, "steps": steps}


def payroll_settings_out(b: Business) -> dict:
    return {"steps": steps_of(b), "auto_day": b.payroll_auto_day, "break_minutes": b.break_minutes,
            "people": named(b) or {"initiators": [], "steps": []}}


class PayrollSettingsIn(BaseModel):
    steps: list[Literal["payroll", "hr", "owner"]] = Field(min_length=1, max_length=3)
    people: PayrollPeopleIn | None = None  # set: approved by these people instead of by role
    auto_day: int | None = Field(default=None, ge=1, le=28)
    break_minutes: int | None = Field(default=None, ge=0, le=180)  # empty: unchanged


@router.get("/settings/payroll")
def get_payroll_settings(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    return payroll_settings_out(b)


@router.put("/settings/payroll")
def set_payroll_settings(data: PayrollSettingsIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Who approves payrolls (in the order payroll officer, HR manager, CEO) and the day each month's is made."""
    b = db.get(Business, person.org_id)
    b.payroll_steps = [s for s in PAYROLL_STEPS if s in data.steps]
    people = check_people(data.people)
    if people != (b.payroll_people or {}):
        # Payrolls waiting for approval start again with the new approvers.
        for run in db.scalars(select(PayrollRun).where(PayrollRun.org_id == b.id, PayrollRun.status == "draft")):
            run.approvals = []
    b.payroll_people = people
    b.payroll_auto_day = data.auto_day
    if data.break_minutes is not None:
        b.break_minutes = data.break_minutes
    db.commit()
    return payroll_settings_out(b)


@router.post("/payroll/runs", status_code=201)
def start_run(data: RunIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = get_group(db, person, data.pay_group_id) if data.pay_group_id else default_group(db, person.org_id)
    if g is None or not g.is_active:
        raise problem(422, "invalid", "pay_group_id")
    if data.period_start is not None:
        start = data.period_start
    elif data.month is not None:
        start = parse_month(data.month)
        if g.frequency != "monthly":
            raise problem(422, "bad_period", "period_start")
    else:
        raise problem(422, "bad_period", "period_start")
    end = period_for(g, start)
    if start > today() or start.year < 2025:
        raise problem(422, "bad_month", "month")  # a period that has started, from 2025 (rates known)
    if db.scalar(select(PayrollRun.id).where(PayrollRun.pay_group_id == g.id, PayrollRun.period_start == start)):
        raise problem(409, "payroll_exists", "month")
    run, skipped = new_run(db, person.org_id, g, start, who(person), str(person.user_id))
    db.flush()
    if run.slips:
        _tell_approvers(db, run, run_steps(db.get(Business, person.org_id))[0])
    db.commit()
    return with_steps(db, person, run, {**run_out(run), "without_contract": skipped})


@router.get("/payroll/runs/{run_id}")
def get_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id)
    out = with_steps(db, person, run, run_out(run))
    if run.status == "draft":
        out["checklists_open"] = checklists.open_before_pay(db, run)  # first or final pay with tasks not done
    return out


class ApproveIn(BaseModel):
    # Approving although some joining or leaving tasks are not done: why (kept in the change history).
    checklists_reason: str | None = Field(default=None, max_length=300)


@router.post("/payroll/runs/{run_id}/refresh")
def refresh_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Pick up new people, salary changes, overtime and rates; allowances, deductions and hours typed in are kept."""
    run = _run(db, person, run_id, lock=True)
    _draft(run)
    skipped = fill(db, run)
    _changed(run, person)
    db.commit()
    return with_steps(db, person, run, {**run_out(run), "without_contract": skipped})


@router.delete("/payroll/runs/{run_id}", status_code=204)
def delete_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id, lock=True)
    _draft(run)
    db.delete(run)
    db.commit()


@router.post("/payroll/runs/{run_id}/approve")
def approve_run(run_id: uuid.UUID, data: ApproveIn | None = None, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id, lock=True)
    _draft(run)
    if not run.slips:
        raise problem(409, "payroll_empty")
    mine = str(person.user_id)
    b = db.get(Business, person.org_id)
    steps = run_steps(b)
    step = waiting_for(run, steps)
    if run.prepared_by_id == mine and step != INITIATE:
        raise problem(409, "approve_other_person")  # whoever made or changed it does not approve it
    if any(a["user_id"] == mine for a in run.approvals or []):
        raise problem(409, "approved_one_step")  # each step is a different person
    if step is None or not can_take_run(person, step, b):
        raise problem(403, "not_your_step")
    if any(s.net < 0 for s in run.slips):
        raise problem(409, "negative_net")
    # Someone's first pay before their joining tasks are done, or final pay before their leaving tasks are done.
    still_open = checklists.open_before_pay(db, run)
    reason = (data.checklists_reason or "").strip() if data else ""
    if still_open and len(reason) < 5:
        raise HTTPException(status_code=409, detail={"code": "checklists_open", "field": "checklists_reason",
                                                     "people": still_open})
    approval = {"step": step, "user_id": mine, "name": who(person), "at": utcnow().isoformat()}
    if still_open:
        approval["checklists_reason"] = reason[:300]
        approval["checklists_open"] = [f"{p['name']} ({p['kind']}): {len(p['tasks'])}" for p in still_open]
    run.approvals = [*(run.approvals or []), approval]
    if len(run.approvals) < len(steps):
        _tell_approvers(db, run, steps[len(run.approvals)])
        db.commit()
        return with_steps(db, person, run, run_out(run))
    # Earlier periods of the same people may have been approved since this draft was worked out.
    items = item_dicts(db, run.pay_group)
    for s in run.slips:
        recompute(db, s, items)
    run.status, run.approved_at = "approved", utcnow()
    run.approved_by = " · ".join(a["name"] for a in run.approvals)[:120]
    from ..events import tell_payroll

    tell_payroll(db, run, "approved")  # for Nezal Finance: the payroll's cost and what is owed
    db.commit()
    return with_steps(db, person, run, run_out(run))


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/payroll/runs/{run_id}/reject")
def reject_run(run_id: uuid.UUID, data: RejectIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Sent back to be corrected: the approvals so far are dropped and HR is told why."""
    from .. import notify

    run = _run(db, person, run_id, lock=True)
    _draft(run)
    b = db.get(Business, person.org_id)
    step = waiting_for(run, run_steps(b))
    if step is None or step == INITIATE or not can_take_run(person, step, b) or run.prepared_by_id == str(person.user_id):
        raise problem(403, "not_your_step")
    run.approvals = []
    b = db.get(Business, person.org_id)
    notify.queue(db, run.org_id, notify.to_hr(db, run.org_id), f"Payroll sent back: {run.pay_group.name} {run.period_start:%B %Y}",
                 f"{who(person)} sent the payroll back to be corrected.\nWhy: {data.note.strip()}\n"
                 f"{notify.link(b.slug, f'/payroll/{run.id}')}", "payroll_rejected", f"payroll-back:{run.id}:{utcnow().timestamp()}")
    db.commit()
    return with_steps(db, person, run, run_out(run))


@router.post("/payroll/runs/{run_id}/paid")
def mark_paid(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id, lock=True)
    if run.status != "approved":
        raise problem(409, "approve_first")
    run.status, run.paid_at = "paid", utcnow()
    from ..events import tell_payroll

    tell_payroll(db, run, "paid")  # for Nezal Finance: net pay out of the bank
    db.commit()
    return run_out(run)


class SlipIn(BaseModel):
    transport: int = Field(default=0, ge=0, le=1_000_000_000)
    housing: int = Field(default=0, ge=0, le=1_000_000_000)
    other_allowances: int = Field(default=0, ge=0, le=1_000_000_000)
    other_deductions: int = Field(default=0, ge=0, le=1_000_000_000)
    deduction_note: str | None = Field(default=None, max_length=200)
    regular_hours: float | None = Field(default=None, ge=0, le=744)  # hourly pay only

    @field_validator("deduction_note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return clean(v)


@router.put("/payroll/slips/{slip_id}")
def update_slip(slip_id: uuid.UUID, data: SlipIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = db.scalar(select(Payslip).where(Payslip.id == slip_id, Payslip.org_id == person.org_id).with_for_update())
    if s is None:
        raise problem(404, "not_found")
    _draft(s.run)
    s.transport, s.housing, s.other_allowances = data.transport, data.housing, data.other_allowances
    s.other_deductions, s.deduction_note = data.other_deductions, data.deduction_note
    if s.pay_basis == "hourly" and data.regular_hours is not None:
        s.regular_hours = round(data.regular_hours * 100)
    recompute(db, s)
    if s.net < 0:
        db.rollback()
        raise problem(422, "negative_net", "other_deductions")
    _changed(s.run, person)
    db.commit()
    return slip_out(s)


# ---------- payslips for staff ----------

@router.get("/me/payslips")
def my_payslips(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = my_employee(db, person)
    if e is None:
        return []
    rows = db.scalars(select(Payslip).join(PayrollRun).where(
        Payslip.employee_id == e.id, PayrollRun.status != "draft").order_by(PayrollRun.period_end.desc()))
    return [slip_out(s) for s in rows]


@router.get("/me/payslips/in-progress")
def my_payslips_in_progress(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Payrolls being prepared that include me: amounts can still change until approved."""
    e = my_employee(db, person)
    if e is None:
        return []
    rows = db.scalars(select(Payslip).join(PayrollRun).where(
        Payslip.employee_id == e.id, PayrollRun.status == "draft").order_by(PayrollRun.period_end.desc()))
    return [slip_out(s) for s in rows]


@router.get("/me/pay")
def my_pay(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """My payroll settings: pay group, position, unit, grade, where I am paid, and my recorded charges."""
    from .employees import current_contract as contract_of

    e = my_employee(db, person)
    if e is None:
        raise problem(404, "no_employee_record")
    g = group_of(db, e)
    c = contract_of(db, e.id)
    pos = db.get(Position, c.position_id) if c and c.position_id else None
    charges = db.scalars(select(EmployeeCharge).where(EmployeeCharge.employee_id == e.id)
                         .order_by(EmployeeCharge.start_month.desc()).limit(60)).all()
    return {
        "pay_group": g.name if g else None, "country": g.country if g else "RW", "currency": g.currency if g else "RWF",
        "decimals": decimals(g) if g else 0, "frequency": g.frequency if g else "monthly",
        "position": pos.name if pos else (c.job_title if c else e.job_title), "level": pos.level if pos else None,
        "index": pos.index if pos else None,
        "unit": (pos.department.name if pos and pos.department else None) or (e.department.name if e.department else None),
        "pay_basis": c.pay_basis if c else None, "salary": monthly_salary(c, pos) if c else None,
        "hourly_rate": c.hourly_rate if c else None, "contract_kind": c.kind if c else None,
        "paid_to": e.bank_account and f"{e.bank_name or ''} {e.bank_account}".strip() or e.momo_number,
        "rssb_number": e.rssb_number, "tin": e.tin,
        "charges": [{"id": str(x.id), "component": x.item.name, "kind": x.item.kind, "start_month": x.start_month.strftime("%Y-%m"),
                     "end_month": x.end_month.strftime("%Y-%m") if x.end_month else None, "amount": x.amount, "note": x.note}
                    for x in charges],
    }


@router.get("/payslips/{slip_id}")
def get_payslip(slip_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = db.scalar(select(Payslip).where(Payslip.id == slip_id, Payslip.org_id == person.org_id))
    if s is not None and not person.can("read_pay"):
        e = my_employee(db, person)  # staff see their own, also while the payroll is in progress
        if e is None or s.employee_id != e.id:
            s = None
    if s is None:
        raise problem(404, "not_found")
    e = s.employee
    return {**slip_out(s), "national_id": e.national_id, "rssb_number": e.rssb_number, "tin": e.tin,
            "department": e.department.name if e.department else None,
            "paid_to": e.bank_account and f"{e.bank_name or ''} {e.bank_account}".strip() or e.momo_number}


# ---------- files for tax offices, social security and the bank ----------

def _amount(value: int, places: int) -> str:
    return str(value) if places == 0 else f"{Decimal(value) / (10 ** places):.{places}f}"


def _line(s: Payslip, code: str, key: str = "amount") -> int:
    return sum(line.get(key, 0) for line in s.lines or [] if line["code"] == code)


@router.get("/payroll/runs/{run_id}/declaration.csv")
def declaration_csv(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Rwanda: the figures for the RRA PAYE and RSSB declarations. USA: the federal figures (Form 941 / 940)."""
    run = _run(db, person, run_id)
    g, places = run.pay_group, decimals(run.pay_group)
    name = f"nezal-declaration-{g.country.lower()}-{run.period_start:%Y-%m-%d}"
    if g.country == "US":
        columns = [("gross", None), ("federal_income_tax", "amount"), ("social_security", "base"), ("social_security", "amount"),
                   ("social_security_er", "amount"), ("medicare", "base"), ("medicare", "amount"),
                   ("additional_medicare", "amount"), ("medicare_er", "amount"), ("futa", "base"), ("futa", "amount")]
        rows = [[s.employee_code, s.employee_name] +
                [_amount(s.gross if code == "gross" else _line(s, code, key), places) for code, key in columns] for s in run.slips]
        rows.append(["", "TOTAL"] + [_amount(sum(s.gross if code == "gross" else _line(s, code, key) for s in run.slips), places)
                                     for code, key in columns])
        return _csv(name, ["code", "employee", "wages", "federal_income_tax", "social_security_wages",
                           "social_security_employee", "social_security_employer", "medicare_wages", "medicare_employee",
                           "additional_medicare", "medicare_employer", "futa_wages", "futa"], rows)
    rows = [[s.employee_code, s.employee_name, s.employee.national_id or "", s.employee.rssb_number or "",
             s.employee.tin or "", s.days_paid, s.basic, s.transport, s.housing, s.other_allowances, s.overtime_pay, s.gross,
             s.paye, s.pension_ee, s.pension_er, s.pension_ee + s.pension_er, s.maternity_ee, s.maternity_er,
             s.maternity_ee + s.maternity_er, s.hazards_er, s.cbhi] for s in run.slips]
    t = run_out(run, with_slips=False)["totals"]
    rows.append(["", "TOTAL", "", "", "", "", t["basic"], t["transport"], t["housing"], t["other_allowances"], t["overtime_pay"],
                 t["gross"], t["paye"], t["pension_ee"], t["pension_er"], t["pension_ee"] + t["pension_er"], t["maternity_ee"],
                 t["maternity_er"], t["maternity_ee"] + t["maternity_er"], t["hazards_er"], t["cbhi"]])
    return _csv(name, ["code", "employee", "national_id", "rssb_number", "tin", "days", "basic", "transport", "housing",
                       "other_allowances", "overtime", "gross", "paye", "pension_employee", "pension_employer", "pension_total",
                       "maternity_employee", "maternity_employer", "maternity_total", "occupational_hazards", "cbhi"], rows)


@router.get("/payroll/runs/{run_id}/payments.csv")
def payments_csv(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Who to pay and where: bank account, or MoMo number when there is no account."""
    run = _run(db, person, run_id)
    if run.status == "draft":
        raise problem(409, "approve_first")
    rows, places = [], decimals(run.pay_group)
    for s in run.slips:
        e = s.employee
        how = "bank" if e.bank_account else ("momo" if e.momo_number else "")
        rows.append([s.employee_code, s.employee_name, how, (e.bank_name or "") if how == "bank" else "",
                     e.bank_account if how == "bank" else (e.momo_number or ""), _amount(s.net, places), run.pay_group.currency])
    return _csv(f"nezal-payments-{run.pay_group.country.lower()}-{run.period_start:%Y-%m-%d}",
                ["code", "employee", "method", "bank", "account_or_number", "net_pay", "currency"], rows)


# ---------- overtime, recorded by hand ----------

class OvertimeIn(BaseModel):
    employee_id: uuid.UUID
    day: date
    hours: float = Field(gt=0, le=24)
    compensation: Literal["pay", "time_off"] = "pay"
    note: str | None = Field(default=None, max_length=300)


def overtime_out(o: Overtime) -> dict:
    return {"id": str(o.id), "employee_id": str(o.employee_id), "employee": o.employee.full_name, "day": o.day.isoformat(),
            "hours": o.hours / 100, "compensation": o.compensation, "note": o.note, "user_name": o.user_name}


def _closed(db: Session, e: Employee, day: date) -> bool:
    """An approved payroll of this person's pay group already covers the day."""
    g = group_of(db, e)
    return g is not None and db.scalar(select(PayrollRun.id).where(
        PayrollRun.pay_group_id == g.id, PayrollRun.status != "draft",
        PayrollRun.period_start <= day, PayrollRun.period_end >= day).limit(1)) is not None


@router.get("/overtime")
def list_overtime(month: str | None = None, employee_id: uuid.UUID | None = None, person: Person = Depends(manager),
                  db: Session = Depends(tenant_db)):
    first = parse_month(month) if month else today().replace(day=1)
    last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
    query = select(Overtime).where(Overtime.org_id == person.org_id, Overtime.day >= first, Overtime.day <= last)
    if employee_id:
        query = query.where(Overtime.employee_id == employee_id)
    rows = db.scalars(query.order_by(Overtime.day.desc(), Overtime.created_at.desc())).all()
    totals: dict[str, dict] = {}
    for o in rows:
        t = totals.setdefault(str(o.employee_id), {"employee_id": str(o.employee_id), "employee": o.employee.full_name,
                                                   "pay": 0.0, "time_off": 0.0})
        t[o.compensation] += o.hours / 100
    return {"month": first.strftime("%Y-%m"), "records": [overtime_out(o) for o in rows],
            "totals": sorted(totals.values(), key=lambda t: t["employee"])}


@router.post("/overtime", status_code=201)
def add_overtime(data: OvertimeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    e = get_employee(db, person, data.employee_id)
    if data.day > today():
        raise problem(422, "future_day", "day")
    if data.day < e.hire_date or (e.left_on and data.day > e.left_on):
        raise problem(422, "not_employed_that_day", "day")
    if data.compensation == "pay" and not e.overtime_eligible:
        raise problem(409, "not_overtime_eligible", "employee_id")
    if _closed(db, e, data.day):
        raise problem(409, "payroll_approved", "day")
    o = Overtime(org_id=person.org_id, employee_id=e.id, employee=e, day=data.day, hours=round(data.hours * 100),
                 compensation=data.compensation, note=clean(data.note), user_name=who(person))
    db.add(o)
    db.commit()
    return overtime_out(o)


@router.delete("/overtime/{overtime_id}", status_code=204)
def delete_overtime(overtime_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    o = db.scalar(select(Overtime).where(Overtime.id == overtime_id, Overtime.org_id == person.org_id))
    if o is None:
        raise problem(404, "not_found")
    if _closed(db, o.employee, o.day):
        raise problem(409, "payroll_approved")
    db.delete(o)
    db.commit()


@router.get("/me/overtime")
def my_overtime(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = my_employee(db, person)
    if e is None:
        return []
    rows = db.scalars(select(Overtime).where(Overtime.employee_id == e.id).order_by(Overtime.day.desc()).limit(60))
    return [overtime_out(o) for o in rows]


# ---------- the pay group's own charges ----------

class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["earning", "deduction", "employer"]
    method: Literal["fixed", "percent_basic", "percent_gross"] = "fixed"
    amount: int = Field(default=0, ge=0, le=1_000_000_000)  # fixed, in the group's smallest unit
    rate: str = Field(default="0", max_length=10)            # percent methods, a share: "0.075"
    taxable: bool = True
    pre_tax: bool = False
    social_base: bool = True
    deduction_type: Literal["contribution", "withholding"] = "withholding"
    applies_to: Literal["everyone", "assigned"] = "everyone"
    position: int = Field(default=0, ge=0, le=999)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def item_out(i: PayItem) -> dict:
    return {"id": str(i.id), "pay_group_id": str(i.pay_group_id), "name": i.name, "kind": i.kind, "method": i.method,
            "amount": i.amount, "rate": i.rate, "taxable": i.taxable, "pre_tax": i.pre_tax, "social_base": i.social_base,
            "deduction_type": i.deduction_type, "applies_to": i.applies_to, "position": i.position, "is_active": i.is_active}


def _apply_item(i: PayItem, data: ItemIn) -> None:
    if data.kind == "earning" and data.method == "percent_gross":
        raise problem(422, "earning_on_gross", "method")
    rate = Decimal(0)
    if data.method != "fixed":
        try:
            rate = Decimal(data.rate.replace(",", "."))
        except InvalidOperation:
            raise problem(422, "invalid", "rate") from None
        if not (Decimal(0) < rate <= Decimal(1)):
            raise problem(422, "invalid", "rate")
    i.name, i.kind, i.method = data.name, data.kind, data.method
    i.amount = data.amount if data.method == "fixed" else 0
    i.rate = format(rate.normalize(), "f") if data.method != "fixed" else "0"
    i.taxable = data.taxable if data.kind == "earning" else True
    i.pre_tax = data.pre_tax if data.kind == "deduction" else False
    i.social_base = data.social_base if data.kind == "earning" else True
    i.deduction_type = data.deduction_type if data.kind == "deduction" else "withholding"
    i.applies_to = data.applies_to
    i.position, i.is_active = data.position, data.is_active


@router.get("/payroll/groups/{group_id}/items")
def list_items(group_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = get_group(db, person, group_id)
    rows = db.scalars(select(PayItem).where(PayItem.pay_group_id == g.id).order_by(PayItem.position, PayItem.created_at))
    return [item_out(i) for i in rows]


@router.post("/payroll/groups/{group_id}/items", status_code=201)
def create_item(group_id: uuid.UUID, data: ItemIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    g = get_group(db, person, group_id)
    i = PayItem(org_id=person.org_id, pay_group_id=g.id)
    _apply_item(i, data)
    db.add(i)
    db.commit()
    return item_out(i)


def _item(db: Session, person: Person, item_id: uuid.UUID) -> PayItem:
    i = db.scalar(select(PayItem).where(PayItem.id == item_id, PayItem.org_id == person.org_id))
    if i is None:
        raise problem(404, "not_found")
    return i


@router.put("/payroll/items/{item_id}")
def update_item(item_id: uuid.UUID, data: ItemIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Approved payslips keep the charges they were made with; drafts take the change when updated."""
    i = _item(db, person, item_id)
    _apply_item(i, data)
    db.commit()
    return item_out(i)


@router.delete("/payroll/items/{item_id}", status_code=204)
def delete_item(item_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    i = _item(db, person, item_id)
    if db.scalar(select(EmployeeCharge.id).where(EmployeeCharge.item_id == i.id).limit(1)):
        raise problem(409, "component_in_use")  # recorded charges use it: switch it off instead
    db.delete(i)
    db.commit()
