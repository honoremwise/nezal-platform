"""Consultants: people with a consultant contract are paid for their services outside payroll (no PAYE, no social
security). Each month HR records what they are paid; the same people as for payroll approve it (whoever made or
changed a payment does not approve it), then it is marked paid.

Rwanda: a 15% withholding tax on service fees (without VAT) is kept back when the consultant is not registered with
RRA or has no recent income tax declaration, and paid to RRA within 15 days after the month it was kept back.
A consultant who files their own declarations (ticked on their record) is paid in full. Sources: RRA, "Types of
withholding tax"; PwC Worldwide Tax Summaries, Rwanda, withholding taxes (both read on 2026-11-19).
USA: nothing is withheld from an independent contractor's pay (they are reported on Form 1099-NEC).
"""

import calendar
import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import Business, ConsultantPayment, Contract, Employee, utcnow
from ..payroll import COUNTRIES
from .api import clean, problem, tenant_db, today, who
from .employees import current_contract, get_employee
from .office import _csv
from .payroll import can_take, group_of, parse_month, steps_of

router = APIRouter(prefix="/api")

# The withholding tax on service fees, by the pay group's country.
SERVICE_WHT = {"RW": "0.15", "US": "0"}
WHT_DAYS = 15  # paid to RRA within 15 days after the month it was kept back


def wht_due(month: date) -> date:
    """The last day to pay RRA the tax kept back in this month."""
    last = month.replace(day=calendar.monthrange(month.year, month.month)[1])
    return last + timedelta(days=WHT_DAYS)


def _money(e: Employee, db: Session) -> tuple[str, str, int]:
    g = group_of(db, e)
    country = g.country if g else "RW"
    return country, COUNTRIES[country]["currency"], COUNTRIES[country]["decimals"]


def _consultant(db: Session, person: Person, employee_id: uuid.UUID) -> tuple[Employee, Contract]:
    e = get_employee(db, person, employee_id)
    c = current_contract(db, e.id)
    if c is None or c.kind != "consultant":
        raise problem(422, "not_a_consultant", "employee_id")
    return e, c


def work_out(p: ConsultantPayment, e: Employee, country: str) -> None:
    """The tax kept back and what the consultant receives, from their tax status now."""
    p.tin, p.declares_tax = e.tin, e.declares_tax
    p.rate = "0" if e.declares_tax else SERVICE_WHT.get(country, "0")
    p.withheld = int((Decimal(p.amount) * Decimal(p.rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    p.net = p.amount - p.withheld


def waiting_for(p: ConsultantPayment, steps: list[str]) -> str | None:
    done = len(p.approvals or [])
    return steps[done] if p.status == "draft" and done < len(steps) else None


def payment_out(db: Session, person: Person, p: ConsultantPayment, steps: list[str]) -> dict:
    step = waiting_for(p, steps)
    mine = str(person.user_id)
    return {"id": str(p.id), "employee_id": str(p.employee_id), "employee": p.employee.full_name, "code": p.employee.code,
            "month": p.month.strftime("%Y-%m"), "description": p.description, "currency": p.currency,
            "decimals": COUNTRIES["US" if p.currency == "USD" else "RW"]["decimals"], "amount": p.amount, "rate": p.rate,
            "withheld": p.withheld, "net": p.net, "tin": p.tin, "declares_tax": p.declares_tax, "status": p.status,
            "approvals": p.approvals or [], "steps": steps, "waiting_for": step, "prepared_by": p.prepared_by,
            "prepared_by_me": p.prepared_by_id == mine, "sent_back": p.sent_back,
            "can_approve": bool(step and can_take(person, step) and p.prepared_by_id != mine
                                and all(a["user_id"] != mine for a in p.approvals or [])),
            "paid_on": p.paid_on.isoformat() if p.paid_on else None,
            "paid_to": p.employee.bank_account and f"{p.employee.bank_name or ''} {p.employee.bank_account}".strip()
            or p.employee.momo_number}


def _tell(db: Session, p: ConsultantPayment, step: str) -> None:
    from .. import notify
    from ..models import HrSession

    b = db.get(Business, p.org_id)
    label = f"{p.employee.full_name}, {p.month:%B %Y}"
    body = (f"A consultant payment ({label}: {p.amount:,} {p.currency}) waits for your approval as "
            f"{'CEO' if step == 'owner' else 'HR manager' if step == 'hr' else 'payroll'}.\n"
            f"{notify.link(b.slug, '/payroll/consultants?month=' + p.month.strftime('%Y-%m'))}")
    key = f"consultant-approve:{p.id}:{len(p.approvals or [])}:{p.prepared_by_id}"
    title = f"Consultant payment to approve: {label}"
    if step == "owner":
        notify.bell(db, p.org_id, notify.ROLE_OWNER, title, body, "consultant_approve", key)
        for email in set(db.scalars(select(HrSession.email).where(HrSession.org_id == p.org_id, HrSession.role == "owner"))):
            notify.queue(db, p.org_id, email, title, body, "consultant_approve", f"{key}:{email.lower()}")
    else:
        notify.queue(db, p.org_id, notify.to_hr(db, p.org_id), title, body, "consultant_approve", key)


def _get(db: Session, person: Person, payment_id: uuid.UUID) -> ConsultantPayment:
    p = db.scalar(select(ConsultantPayment).where(ConsultantPayment.id == payment_id, ConsultantPayment.org_id == person.org_id)
                  .with_for_update())
    if p is None:
        raise problem(404, "not_found")
    return p


# ---------- consultants and their tax status ----------

@router.get("/consultants")
def list_consultants(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    out = []
    for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.status == "active")
                        .order_by(Employee.first_name, Employee.last_name)):
        c = current_contract(db, e.id)
        if c is None or c.kind != "consultant":
            continue
        country, currency, places = _money(e, db)
        out.append({"id": str(e.id), "name": e.full_name, "code": e.code, "job_title": c.job_title or e.job_title,
                    "tin": e.tin, "declares_tax": e.declares_tax, "fee": c.gross_salary if c.pay_basis == "salary" else None,
                    "country": country, "currency": currency, "decimals": places,
                    "rate": "0" if e.declares_tax else SERVICE_WHT.get(country, "0")})
    return out


class TaxStatusIn(BaseModel):
    declares_tax: bool


@router.put("/employees/{employee_id}/tax-status")
def set_tax_status(employee_id: uuid.UUID, data: TaxStatusIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Whether this consultant files their own tax declarations (then nothing is kept back). Draft payments follow."""
    e, _ = _consultant(db, person, employee_id)
    e.declares_tax = data.declares_tax
    country, _, _ = _money(e, db)
    for p in db.scalars(select(ConsultantPayment).where(ConsultantPayment.employee_id == e.id, ConsultantPayment.status == "draft")):
        work_out(p, e, country)
        p.approvals, p.prepared_by, p.prepared_by_id = [], who(person), str(person.user_id)
    db.commit()
    return {"declares_tax": e.declares_tax}


# ---------- monthly payments ----------

class PaymentIn(BaseModel):
    employee_id: uuid.UUID
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    description: str = Field(min_length=1, max_length=200)
    amount: int = Field(gt=0, le=2_000_000_000)  # the fee without VAT, in the smallest unit

    @field_validator("description")
    @classmethod
    def _clean(cls, v: str) -> str:
        return clean(v) or ""


class PaymentChange(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount: int = Field(gt=0, le=2_000_000_000)

    @field_validator("description")
    @classmethod
    def _clean(cls, v: str) -> str:
        return clean(v) or ""


def _totals(rows: list[ConsultantPayment]) -> list[dict]:
    out: dict[str, dict] = {}
    for p in rows:
        t = out.setdefault(p.currency, {"currency": p.currency, "amount": 0, "withheld": 0, "net": 0})
        t["amount"] += p.amount
        t["withheld"] += p.withheld
        t["net"] += p.net
    return list(out.values())


@router.get("/consultant-payments")
def list_payments(month: str | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    start = parse_month(month) if month else today().replace(day=1)
    steps = steps_of(db.get(Business, person.org_id))
    rows = db.scalars(select(ConsultantPayment).where(ConsultantPayment.org_id == person.org_id, ConsultantPayment.month == start)
                      .order_by(ConsultantPayment.created_at)).all()
    paid_for = {p.employee_id for p in rows}
    missing = [c for c in list_consultants(person, db) if uuid.UUID(c["id"]) not in paid_for]
    return {"month": start.strftime("%Y-%m"), "steps": steps, "payments": [payment_out(db, person, p, steps) for p in rows],
            "totals": _totals(list(rows)), "not_paid_yet": missing}


@router.post("/consultant-payments", status_code=201)
def add_payment(data: PaymentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    e, _ = _consultant(db, person, data.employee_id)
    start = parse_month(data.month)
    if start > today() or start < e.hire_date.replace(day=1):
        raise problem(422, "bad_month", "month")
    country, currency, _ = _money(e, db)
    p = ConsultantPayment(org_id=person.org_id, employee_id=e.id, employee=e, month=start, description=data.description,
                          currency=currency, amount=data.amount, status="draft", approvals=[], prepared_by=who(person),
                          prepared_by_id=str(person.user_id))
    work_out(p, e, country)
    db.add(p)
    db.flush()
    steps = steps_of(db.get(Business, person.org_id))
    _tell(db, p, steps[0])
    db.commit()
    return payment_out(db, person, p, steps)


@router.put("/consultant-payments/{payment_id}")
def change_payment(payment_id: uuid.UUID, data: PaymentChange, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = _get(db, person, payment_id)
    if p.status != "draft":
        raise problem(409, "payment_approved")
    country, _, _ = _money(p.employee, db)
    p.description, p.amount = data.description, data.amount
    work_out(p, p.employee, country)
    # Changed: approvals start again, and whoever changed it does not approve it.
    p.approvals, p.prepared_by, p.prepared_by_id, p.sent_back = [], who(person), str(person.user_id), None
    steps = steps_of(db.get(Business, person.org_id))
    _tell(db, p, steps[0])
    db.commit()
    return payment_out(db, person, p, steps)


@router.delete("/consultant-payments/{payment_id}", status_code=204)
def delete_payment(payment_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = _get(db, person, payment_id)
    if p.status != "draft":
        raise problem(409, "payment_approved")
    db.delete(p)
    db.commit()


@router.post("/consultant-payments/{payment_id}/approve")
def approve_payment(payment_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    p = _get(db, person, payment_id)
    if p.status != "draft":
        raise problem(409, "payment_approved")
    mine = str(person.user_id)
    if p.prepared_by_id == mine:
        raise problem(409, "approve_other_person")
    if any(a["user_id"] == mine for a in p.approvals or []):
        raise problem(409, "approved_one_step")
    steps = steps_of(db.get(Business, person.org_id))
    step = waiting_for(p, steps)
    if step is None or not can_take(person, step):
        raise problem(403, "not_your_step")
    p.approvals = [*(p.approvals or []), {"step": step, "user_id": mine, "name": who(person), "at": utcnow().isoformat()}]
    if len(p.approvals) < len(steps):
        _tell(db, p, steps[len(p.approvals)])
    else:
        p.status, p.approved_at = "approved", utcnow()
    db.commit()
    return payment_out(db, person, p, steps)


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/consultant-payments/{payment_id}/reject")
def reject_payment(payment_id: uuid.UUID, data: RejectIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Sent back to be corrected: the approvals so far are dropped and HR is told why."""
    from .. import notify

    p = _get(db, person, payment_id)
    steps = steps_of(db.get(Business, person.org_id))
    step = waiting_for(p, steps)
    if step is None or not can_take(person, step) or p.prepared_by_id == str(person.user_id):
        raise problem(403, "not_your_step")
    p.approvals, p.sent_back = [], data.note.strip()
    b = db.get(Business, person.org_id)
    notify.queue(db, p.org_id, notify.to_hr(db, p.org_id), f"Consultant payment sent back: {p.employee.full_name}, {p.month:%B %Y}",
                 f"{who(person)} sent it back to be corrected.\nWhy: {p.sent_back}\n"
                 f"{notify.link(b.slug, '/payroll/consultants?month=' + p.month.strftime('%Y-%m'))}",
                 "consultant_rejected", f"consultant-back:{p.id}:{utcnow().timestamp()}")
    db.commit()
    return payment_out(db, person, p, steps)


class PaidIn(BaseModel):
    paid_on: date | None = None


@router.post("/consultant-payments/{payment_id}/paid")
def mark_paid(payment_id: uuid.UUID, data: PaidIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Paid: the day decides the month whose withholding tax report it falls in."""
    p = _get(db, person, payment_id)
    if p.status != "approved":
        raise problem(409, "approve_first")
    day = data.paid_on or today()
    if day > today() or day < p.month:
        raise problem(422, "invalid", "paid_on")
    p.status, p.paid_on = "paid", day
    db.commit()
    return payment_out(db, person, p, steps_of(db.get(Business, person.org_id)))


# ---------- the withholding tax to declare and pay ----------

def _kept_back(db: Session, org_id, start: date) -> list[ConsultantPayment]:
    end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
    return list(db.scalars(select(ConsultantPayment).where(
        ConsultantPayment.org_id == org_id, ConsultantPayment.status == "paid", ConsultantPayment.withheld > 0,
        ConsultantPayment.paid_on >= start, ConsultantPayment.paid_on <= end).order_by(ConsultantPayment.paid_on)))


@router.get("/consultant-payments/withholding")
def withholding(month: str | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The tax kept back from consultants paid in a month, to declare and pay to RRA."""
    start = parse_month(month) if month else today().replace(day=1)
    rows = _kept_back(db, person.org_id, start)
    return {"month": start.strftime("%Y-%m"), "due_by": wht_due(start).isoformat(), "rate": SERVICE_WHT["RW"],
            "rows": [{"employee": p.employee.full_name, "code": p.employee.code, "tin": p.tin, "national_id": p.employee.national_id,
                      "paid_on": p.paid_on.isoformat(), "description": p.description, "currency": p.currency, "amount": p.amount,
                      "rate": p.rate, "withheld": p.withheld} for p in rows],
            "totals": _totals(rows)}


@router.get("/consultant-payments/withholding.csv")
def withholding_csv(month: str, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    start = parse_month(month)
    rows = [[p.employee.code, p.employee.full_name, p.tin or "", p.employee.national_id or "", p.paid_on.isoformat(),
             p.description, p.amount, p.rate, p.withheld, p.currency] for p in _kept_back(db, person.org_id, start)]
    rows.append(["", "TOTAL", "", "", "", "", sum(r[6] for r in rows), "", sum(r[8] for r in rows), ""])
    return _csv(f"nezal-withholding-tax-{start:%Y-%m}", ["code", "consultant", "tin", "national_id", "paid_on", "service",
                                                        "amount_without_vat", "rate", "tax_withheld", "currency"], rows)


def due_reminders(db: Session, b: Business, day: date) -> int:
    """From the 5th, a reminder (once) to declare and pay last month's withholding tax by its deadline."""
    from .. import notify

    if day.day < 5:
        return 0
    last = (day.replace(day=1) - timedelta(days=1)).replace(day=1)
    rows = _kept_back(db, b.id, last)
    if not rows:
        return 0
    due = wht_due(last)
    if day > due:
        return 0
    total = sum(p.withheld for p in rows if p.currency == "RWF")
    notify.queue(db, b.id, notify.to_hr(db, b.id), f"Withholding tax to pay by {due:%d %B}: {total:,} RWF",
                 f"{len(rows)} consultant payment(s) in {last:%B %Y} had withholding tax kept back ({total:,} RWF). "
                 f"Declare and pay it to RRA by {due:%d %B %Y}.\n"
                 f"{notify.link(b.slug, '/payroll/consultants?month=' + last.strftime('%Y-%m'))}",
                 "withholding_due", f"withholding-due:{last:%Y-%m}")
    return 1
