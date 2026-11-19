"""Monthly payroll: draft from contracts, adjust allowances and deductions, approve, mark paid.
Payslips for staff, the PAYE/RSSB declaration figures and the payment list for bank or MoMo."""

import calendar
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import Employee, PayrollRun, Payslip, utcnow
from ..payroll import rates_for, work_out
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import current_contract
from .office import _csv

router = APIRouter(prefix="/api")

TOTALS = ("basic", "transport", "housing", "other_allowances", "gross", "paye", "pension_ee", "pension_er",
          "maternity_ee", "maternity_er", "hazards_er", "cbhi", "other_deductions", "net", "employer_cost")


def month_range(month: date) -> tuple[date, date, int]:
    days = calendar.monthrange(month.year, month.month)[1]
    return month, month.replace(day=days), days


def parse_month(text: str) -> date:
    try:
        year, month = (int(x) for x in text.split("-"))
        return date(year, month, 1)
    except (ValueError, TypeError):
        raise problem(422, "bad_month", "month") from None


def slip_out(s: Payslip) -> dict:
    data = {k: getattr(s, k) for k in TOTALS}
    data.update({"id": str(s.id), "run_id": str(s.run_id), "month": s.run.month.strftime("%Y-%m"), "status": s.run.status,
                 "employee_id": str(s.employee_id), "employee": s.employee_name, "code": s.employee_code,
                 "job_title": s.job_title, "days_paid": s.days_paid, "days_in_month": s.days_in_month,
                 "contract_salary": s.contract_salary, "deduction_note": s.deduction_note, "rates": s.rates})
    return data


def run_out(run: PayrollRun, with_slips: bool = True) -> dict:
    data = {"id": str(run.id), "month": run.month.strftime("%Y-%m"), "status": run.status, "user_name": run.user_name,
            "approved_by": run.approved_by, "approved_at": run.approved_at.isoformat() if run.approved_at else None,
            "paid_at": run.paid_at.isoformat() if run.paid_at else None, "employees": len(run.slips),
            "totals": {k: sum(getattr(s, k) for s in run.slips) for k in TOTALS}}
    if with_slips:
        data["slips"] = [slip_out(s) for s in run.slips]
    return data


def recompute(s: Payslip) -> None:
    pay = work_out(s.basic, s.transport, s.housing, s.other_allowances, s.other_deductions, s.rates)
    for field in ("gross", "paye", "pension_ee", "pension_er", "maternity_ee", "maternity_er", "hazards_er", "cbhi",
                  "net", "employer_cost"):
        setattr(s, field, getattr(pay, field))


def fill(db: Session, person: Person, run: PayrollRun) -> list[dict]:
    """Make or update a slip for everyone employed in the month with a contract. Returns who was left out."""
    first, last, days = month_range(run.month)
    rates = rates_for(run.month)
    have = {s.employee_id: s for s in run.slips}
    previous = db.scalar(select(PayrollRun).where(PayrollRun.org_id == person.org_id, PayrollRun.month < run.month)
                         .order_by(PayrollRun.month.desc()).limit(1))
    before = {s.employee_id: s for s in previous.slips} if previous else {}
    skipped = []
    people = db.scalars(select(Employee).where(
        Employee.org_id == person.org_id, Employee.hire_date <= last,
        or_(Employee.left_on.is_(None), Employee.left_on >= first)).order_by(Employee.first_name, Employee.last_name))
    for e in people:
        start, end = max(first, e.hire_date), min(last, e.left_on or last)
        contract = current_contract(db, e.id, end) or current_contract(db, e.id, start)
        if contract is None:
            skipped.append({"id": str(e.id), "name": e.full_name})
            continue
        worked = (end - start).days + 1
        basic = contract.gross_salary if worked == days else round(contract.gross_salary * worked / days)
        s = have.get(e.id)
        if s is None:
            last_slip = before.get(e.id)  # allowances usually repeat from month to month
            s = Payslip(org_id=person.org_id, employee_id=e.id, transport=last_slip.transport if last_slip else 0,
                        housing=last_slip.housing if last_slip else 0,
                        other_allowances=last_slip.other_allowances if last_slip else 0, other_deductions=0)
            run.slips.append(s)
        s.employee_name, s.employee_code, s.job_title = e.full_name, e.code, contract.job_title or e.job_title
        s.days_paid, s.days_in_month, s.contract_salary, s.basic, s.rates = worked, days, contract.gross_salary, basic, rates
        recompute(s)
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


@router.get("/payroll/rates")
def current_rates(month: str | None = None, person: Person = Depends(manager)):
    """The rates a payroll for this month (default: this month) would use, and where they come from."""
    return rates_for(parse_month(month) if month else today().replace(day=1))


class RunIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


@router.get("/payroll/runs")
def list_runs(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    runs = db.scalars(select(PayrollRun).where(PayrollRun.org_id == person.org_id).order_by(PayrollRun.month.desc()))
    return [run_out(r, with_slips=False) for r in runs]


@router.post("/payroll/runs", status_code=201)
def start_run(data: RunIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    month = parse_month(data.month)
    now = today()
    if month > now.replace(day=1) or month.year < 2025:
        raise problem(422, "bad_month", "month")  # this month or earlier, from 2025 (rates known)
    if db.scalar(select(PayrollRun.id).where(PayrollRun.org_id == person.org_id, PayrollRun.month == month)):
        raise problem(409, "payroll_exists", "month")
    run = PayrollRun(org_id=person.org_id, month=month, status="draft", user_name=who(person))
    db.add(run)
    skipped = fill(db, person, run)
    db.commit()
    return {**run_out(run), "without_contract": skipped}


@router.get("/payroll/runs/{run_id}")
def get_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return run_out(_run(db, person, run_id))


@router.post("/payroll/runs/{run_id}/refresh")
def refresh_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Pick up new people and salary changes; the allowances and deductions typed in are kept."""
    run = _run(db, person, run_id, lock=True)
    _draft(run)
    skipped = fill(db, person, run)
    db.commit()
    return {**run_out(run), "without_contract": skipped}


@router.delete("/payroll/runs/{run_id}", status_code=204)
def delete_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id, lock=True)
    _draft(run)
    db.delete(run)
    db.commit()


@router.post("/payroll/runs/{run_id}/approve")
def approve_run(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id, lock=True)
    _draft(run)
    if not run.slips:
        raise problem(409, "payroll_empty")
    if any(s.net < 0 for s in run.slips):
        raise problem(409, "negative_net")
    run.status, run.approved_by, run.approved_at = "approved", who(person), utcnow()
    db.commit()
    return run_out(run)


@router.post("/payroll/runs/{run_id}/paid")
def mark_paid(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id, lock=True)
    if run.status != "approved":
        raise problem(409, "approve_first")
    run.status, run.paid_at = "paid", utcnow()
    db.commit()
    return run_out(run)


class SlipIn(BaseModel):
    transport: int = Field(default=0, ge=0, le=100_000_000)
    housing: int = Field(default=0, ge=0, le=100_000_000)
    other_allowances: int = Field(default=0, ge=0, le=100_000_000)
    other_deductions: int = Field(default=0, ge=0, le=100_000_000)
    deduction_note: str | None = Field(default=None, max_length=200)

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
    recompute(s)
    if s.net < 0:
        db.rollback()
        raise problem(422, "negative_net", "other_deductions")
    db.commit()
    return slip_out(s)


# ---------- payslips for staff ----------

@router.get("/me/payslips")
def my_payslips(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = my_employee(db, person)
    if e is None:
        return []
    rows = db.scalars(select(Payslip).join(PayrollRun).where(
        Payslip.employee_id == e.id, PayrollRun.status != "draft").order_by(PayrollRun.month.desc()))
    return [slip_out(s) for s in rows]


@router.get("/payslips/{slip_id}")
def get_payslip(slip_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = db.scalar(select(Payslip).where(Payslip.id == slip_id, Payslip.org_id == person.org_id))
    if s is not None and not person.can_manage:
        e = my_employee(db, person)
        if e is None or s.employee_id != e.id or s.run.status == "draft":
            s = None
    if s is None:
        raise problem(404, "not_found")
    e = s.employee
    return {**slip_out(s), "national_id": e.national_id, "rssb_number": e.rssb_number, "tin": e.tin,
            "department": e.department.name if e.department else None,
            "paid_to": e.bank_account and f"{e.bank_name or ''} {e.bank_account}".strip() or e.momo_number}


# ---------- files for RRA, RSSB and the bank ----------

@router.get("/payroll/runs/{run_id}/declaration.csv")
def declaration_csv(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The figures to copy into the RRA e-Tax PAYE declaration and the RSSB contributions declaration."""
    run = _run(db, person, run_id)
    rows = [[s.employee_code, s.employee_name, s.employee.national_id or "", s.employee.rssb_number or "",
             s.employee.tin or "", s.days_paid, s.basic, s.transport, s.housing, s.other_allowances, s.gross, s.paye,
             s.pension_ee, s.pension_er, s.pension_ee + s.pension_er, s.maternity_ee, s.maternity_er,
             s.maternity_ee + s.maternity_er, s.hazards_er, s.cbhi] for s in run.slips]
    t = run_out(run, with_slips=False)["totals"]
    rows.append(["", "TOTAL", "", "", "", "", t["basic"], t["transport"], t["housing"], t["other_allowances"], t["gross"],
                 t["paye"], t["pension_ee"], t["pension_er"], t["pension_ee"] + t["pension_er"], t["maternity_ee"],
                 t["maternity_er"], t["maternity_ee"] + t["maternity_er"], t["hazards_er"], t["cbhi"]])
    return _csv(f"nezal-declaration-{run.month:%Y-%m}",
                ["code", "employee", "national_id", "rssb_number", "tin", "days", "basic", "transport", "housing",
                 "other_allowances", "gross", "paye", "pension_employee", "pension_employer", "pension_total",
                 "maternity_employee", "maternity_employer", "maternity_total", "occupational_hazards", "cbhi"], rows)


@router.get("/payroll/runs/{run_id}/payments.csv")
def payments_csv(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Who to pay and where: bank account, or MoMo number when there is no account."""
    run = _run(db, person, run_id)
    if run.status == "draft":
        raise problem(409, "approve_first")
    rows = []
    for s in run.slips:
        e = s.employee
        how = "bank" if e.bank_account else ("momo" if e.momo_number else "")
        rows.append([s.employee_code, s.employee_name, how, (e.bank_name or "") if how == "bank" else "",
                     e.bank_account if how == "bank" else (e.momo_number or ""), s.net])
    return _csv(f"nezal-payments-{run.month:%Y-%m}", ["code", "employee", "method", "bank", "account_or_number", "net_pay"], rows)
