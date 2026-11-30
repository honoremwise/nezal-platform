"""What goes around a payroll: payslips as PDF (and by email), corrections after approval, payment files for the
bank and mobile money, the accountant's journal, and final pay when someone leaves (with a certificate of service).

Corrections never edit an approved payroll: an arrear or a recovery is recorded as a charge of a later month, so
every approved payslip stays exactly as it was paid.
"""

import csv
import io
import uuid
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..events import tell_left
from .. import checklists
from .. import notify, pdf
from ..auth import Person, current_person, manager
from ..models import Business, Contract, Department, Employee, EmployeeCharge, LeaveType, PayGroup, PayItem, PayrollRun, Payslip, monthly_salary
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import current_contract, get_employee
from .leave import balances
from .payroll import _amount, _run, decimals, group_of, parse_month

router = APIRouter(prefix="/api")

LINE_NAMES = {"basic": "Basic salary", "transport": "Transport allowance", "housing": "Housing allowance",
              "other_allowances": "Other allowances", "overtime": "Overtime", "paye": "PAYE (income tax)",
              "pension": "Pension (employee)", "maternity": "Maternity leave (employee)", "cbhi": "Community health (CBHI)",
              "other_deductions": "Other deductions", "pension_er": "Pension (employer)", "maternity_er": "Maternity leave (employer)",
              "hazards": "Occupational hazards", "federal_income_tax": "Federal income tax", "social_security": "Social Security",
              "medicare": "Medicare", "additional_medicare": "Additional Medicare", "social_security_er": "Social Security (employer)",
              "medicare_er": "Medicare (employer)", "futa": "Federal unemployment (FUTA)"}


def line_name(line: dict) -> str:
    name = line.get("label") if line["code"] == "item" else LINE_NAMES.get(line["code"], line["code"].replace("_", " ").capitalize())
    if line.get("rate"):
        name = f"{name} ({Decimal(line['rate']) * 100:.2f}%)".replace(".00%", "%")
    return name or ""


def _money(n: int, places: int) -> str:
    value = Decimal(n) / (10 ** places)
    return f"{value:,.{places}f}"


def period_label(run: PayrollRun) -> str:
    if run.pay_group.frequency == "monthly":
        return run.period_start.strftime("%B %Y")
    return f"{run.period_start:%d %b %Y} – {run.period_end:%d %b %Y}"


# ---------- payslip PDF ----------

def payslip_pdf(db: Session, s: Payslip) -> bytes:
    run, g, e = s.run, s.run.pay_group, s.employee
    business = db.get(Business, s.org_id)
    places, cur = decimals(g), g.currency
    navy, grey, line_c = (0.075, 0.125, 0.23), (0.4, 0.44, 0.52), (0.85, 0.87, 0.9)
    p = pdf.Page()
    p.color(*navy).text(40, 60, business.name, 18, bold=True)
    p.color(*grey).text(40, 78, "Payslip", 11)
    p.color(*navy).text(555, 60, period_label(run), 14, bold=True, align="right")
    p.color(*grey).text(555, 78, f"{run.period_start:%d %b %Y} – {run.period_end:%d %b %Y}", 9, align="right")
    p.color(*line_c, stroke=True).line(40, 92, 555, 92, 1)
    facts = [("Employee", s.employee_name), ("Code", s.employee_code or ""), ("Position", s.position_name or s.job_title or ""),
             ("Unit", s.unit or (e.department.name if e.department else "")), ("Level", s.level or ""),
             ("National ID", e.national_id or ""), ("RSSB number", e.rssb_number or ""),
             ("Days paid", f"{s.days_paid} of {s.days_in_month}"),
             ("Paid to", (f"{e.bank_name or ''} {e.bank_account}".strip() if e.bank_account else e.momo_number) or "")]
    y = 112
    for i, (label, value) in enumerate(f for f in facts if f[1]):
        x = 40 if i % 2 == 0 else 300
        p.color(*grey).text(x, y, label, 8, bold=True)
        p.color(*navy).text(x + 80, y, str(value)[:45], 9)
        if i % 2 == 1:
            y += 16
    y += 28

    def table(title: str, rows: list[tuple[str, int]], total_label: str, total: int, y: float) -> float:
        p.color(*navy).text(40, y, title, 11, bold=True)
        y += 16
        for name, amount in rows:
            p.color(*navy).text(48, y, name[:70], 9)
            p.text(555, y, _money(amount, places), 9, align="right")
            y += 14
        p.color(*line_c, stroke=True).line(40, y - 6, 555, y - 6, 0.6)
        p.color(*navy).text(48, y + 6, total_label, 10, bold=True)
        p.text(555, y + 6, f"{_money(total, places)} {cur}", 10, bold=True, align="right")
        return y + 32

    lines = s.lines or []
    earnings = [(line_name(x), x["amount"]) for x in lines if x["kind"] == "earning" and (x["amount"] or x["code"] == "basic")]
    yours = [(line_name(x) if x["code"] != "other_deductions" else (s.deduction_note or "Other deductions"), x["amount"])
             for x in lines if x["kind"] in ("tax", "deduction") and x["amount"]]
    employer = [(line_name(x), x["amount"]) for x in lines if x["kind"] == "employer" and x["amount"]]
    y = table("Earnings", earnings, "Gross pay", s.gross, y)
    y = table("Taxes and deductions", yours, "Total taken", sum(amount for _, amount in yours), y)
    p.color(0.043, 0.478, 0.361).rect(40, y - 4, 515, 30, fill=True)
    p.color(1, 1, 1).text(52, y + 15, "NET PAY", 12, bold=True)
    p.text(543, y + 15, f"{_money(s.net, places)} {cur}", 13, bold=True, align="right")
    y += 56
    if employer:
        y = table("Paid by the employer on top", employer, "Cost to the employer", s.employer_cost, y)
    p.color(*grey).text(40, 800, f"Made with Nezal HR · payslip {str(s.id)[:8].upper()} · "
                                 f"{'approved' if run.status != 'draft' else 'DRAFT, not final'}", 8)
    return pdf.build([p], f"Payslip {period_label(run)} - {s.employee_name}")


def _slip(db: Session, person: Person, slip_id: uuid.UUID) -> Payslip:
    s = db.scalar(select(Payslip).where(Payslip.id == slip_id, Payslip.org_id == person.org_id))
    if s is not None and not person.can("read_pay"):
        mine = my_employee(db, person)
        if mine is None or s.employee_id != mine.id:
            s = None
    if s is None:
        raise problem(404, "not_found")
    return s


@router.get("/payslips/{slip_id}/payslip.pdf")
def payslip_file(slip_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = _slip(db, person, slip_id)
    from ..audit import viewed
    viewed(db, person, s.employee_id, "payslip")
    name = f"payslip-{s.run.period_start:%Y-%m}-{(s.employee_code or 'employee').lower()}.pdf"
    return Response(payslip_pdf(db, s), media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="{name}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.post("/payroll/runs/{run_id}/email-payslips")
def email_payslips(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Each person gets their payslip (PDF) by email, once. Only for approved payrolls."""
    run = _run(db, person, run_id)
    if run.status == "draft":
        raise problem(409, "approve_first")
    business = db.get(Business, person.org_id)
    sent, without = 0, []
    for s in run.slips:
        e = s.employee
        if not e.email:
            without.append(s.employee_name)
            continue
        name = f"payslip-{run.period_start:%Y-%m}.pdf"
        sent += notify.queue(db, person.org_id, e.email, f"Your payslip: {period_label(run)}",
                             f"Hello {e.first_name},\n\nYour payslip for {period_label(run)} is attached. Net pay: "
                             f"{_money(s.net, decimals(run.pay_group))} {run.pay_group.currency}.\n"
                             f"You can also see it in Nezal HR: {notify.link(business.slug, f'/payslips/{s.id}')}",
                             "payslip", f"payslip:{s.id}", attachments=[(name, payslip_pdf(db, s), "application/pdf")])
    db.commit()
    return {"sent": sent, "without_email": without}


# ---------- corrections after approval ----------

def ensure_item(db: Session, g: PayGroup, name: str, kind: str, taxable: bool = True) -> PayItem:
    """A salary component the system needs (arrears, recovery, leave pay...): made once per pay group, given only
    through charges."""
    item = db.scalar(select(PayItem).where(PayItem.pay_group_id == g.id, PayItem.name == name, PayItem.kind == kind))
    if item is None:
        item = PayItem(org_id=g.org_id, pay_group_id=g.id, name=name, kind=kind, method="fixed", amount=0, rate="0",
                       taxable=taxable, pre_tax=False, social_base=True, deduction_type="withholding", applies_to="assigned",
                       position=800, is_active=True)
        db.add(item)
        db.flush()
    return item


class CorrectionIn(BaseModel):
    kind: Literal["arrears", "recovery"]
    amount: int = Field(gt=0, le=2_000_000_000)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")  # the month whose payroll takes it
    note: str | None = Field(default=None, max_length=200)


@router.post("/payroll/slips/{slip_id}/correction", status_code=201)
def correct(slip_id: uuid.UUID, data: CorrectionIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Pay what was missed (arrears) or take back what was overpaid (recovery) in a later payroll."""
    s = db.scalar(select(Payslip).where(Payslip.id == slip_id, Payslip.org_id == person.org_id))
    if s is None:
        raise problem(404, "not_found")
    if s.run.status == "draft":
        raise problem(409, "still_draft")  # a draft is simply updated
    month = parse_month(data.month)
    if month <= s.run.period_end.replace(day=1) and s.run.pay_group.frequency == "monthly":
        raise problem(422, "later_month", "month")
    g = s.run.pay_group
    taken = db.scalar(select(PayrollRun.id).where(PayrollRun.pay_group_id == g.id, PayrollRun.status != "draft",
                                                  PayrollRun.period_start <= month + timedelta(days=27), PayrollRun.period_end >= month))
    if taken:
        raise problem(409, "payroll_approved", "month")
    item = ensure_item(db, g, "Arrears" if data.kind == "arrears" else "Overpayment recovery",
                       "earning" if data.kind == "arrears" else "deduction")
    note = clean(data.note) or f"Correction of {period_label(s.run)}"
    c = EmployeeCharge(org_id=person.org_id, employee_id=s.employee_id, item_id=item.id, start_month=month, end_month=None,
                       amount=data.amount, note=note[:200], user_name=who(person))
    db.add(c)
    db.commit()
    return {"id": str(c.id), "component": item.name, "month": data.month, "amount": c.amount, "note": c.note}


# ---------- payment files ----------

PAYMENT_COLUMNS = {"code": "Employee code", "name": "Name", "national_id": "National ID", "method": "Method", "bank": "Bank",
                   "account": "Account or number", "amount": "Amount", "currency": "Currency", "reference": "Reference",
                   "phone": "Phone"}
DEFAULT_FILE = {"columns": ["code", "name", "method", "bank", "account", "amount", "currency"], "delimiter": ",", "header": True}


class PaymentFileIn(BaseModel):
    columns: list[Literal["code", "name", "national_id", "method", "bank", "account", "amount", "currency", "reference", "phone"]] = \
        Field(min_length=1, max_length=10)
    delimiter: Literal[",", ";", "\t", "|"] = ","
    header: bool = True


@router.get("/settings/payment-file")
def get_payment_file(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return {**DEFAULT_FILE, **(db.get(Business, person.org_id).payment_file or {}), "available": PAYMENT_COLUMNS}


@router.put("/settings/payment-file")
def set_payment_file(data: PaymentFileIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The bank or the mobile money service says which columns their bulk payment file needs: set them here."""
    b = db.get(Business, person.org_id)
    b.payment_file = data.model_dump()
    db.commit()
    return {**b.payment_file, "available": PAYMENT_COLUMNS}


@router.get("/payroll/runs/{run_id}/payment-file.csv")
def payment_file(run_id: uuid.UUID, channel: Literal["all", "bank", "momo"] = "all", person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    """Net pay to send, in the company's layout: everyone, or only those paid by bank, or only by mobile money."""
    run = _run(db, person, run_id)
    if run.status == "draft":
        raise problem(409, "approve_first")
    layout = {**DEFAULT_FILE, **(db.get(Business, person.org_id).payment_file or {})}
    places, ref = decimals(run.pay_group), f"Salary {run.period_start:%Y-%m}"
    out = io.StringIO()
    out.write("﻿")
    w = csv.writer(out, delimiter=layout["delimiter"])
    if layout["header"]:
        w.writerow([PAYMENT_COLUMNS[c] for c in layout["columns"]])
    for s in sorted(run.slips, key=lambda x: x.employee_name):
        e = s.employee
        how = "bank" if e.bank_account else ("momo" if e.momo_number else "")
        if channel != "all" and how != channel:
            continue
        values = {"code": s.employee_code or "", "name": s.employee_name, "national_id": e.national_id or "", "method": how,
                  "bank": (e.bank_name or "") if how == "bank" else "",
                  "account": e.bank_account if how == "bank" else (e.momo_number or ""), "amount": _amount(s.net, places),
                  "currency": run.pay_group.currency, "reference": ref, "phone": e.phone or ""}
        w.writerow([values[c] for c in layout["columns"]])
    name = f"nezal-pay-{channel}-{run.period_start:%Y-%m-%d}.csv"
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- the accountant's journal ----------

JOURNAL_LINES = {"salaries": "Salaries and wages (expense)", "employer_contributions": "Employer contributions (expense)",
                 "net_pay": "Net salaries to pay", "income_tax": "Income tax to pay", "social_security": "Social security to pay",
                 "other_deductions": "Deductions to pay (loans, advances, insurance...)", "employer_payable": "Employer contributions to pay"}
SOCIAL = {"pension", "maternity", "cbhi", "social_security", "medicare", "additional_medicare"}
INCOME_TAX = {"paye", "federal_income_tax"}


class JournalIn(BaseModel):
    accounts: dict[Literal["salaries", "employer_contributions", "net_pay", "income_tax", "social_security", "other_deductions",
                           "employer_payable"], str] = Field(default_factory=dict)


@router.get("/settings/journal-accounts")
def get_journal(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return {"accounts": db.get(Business, person.org_id).journal_accounts or {}, "lines": JOURNAL_LINES}


@router.put("/settings/journal-accounts")
def set_journal(data: JournalIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    b.journal_accounts = {k: v.strip()[:30] for k, v in data.accounts.items() if v.strip()}
    db.commit()
    return {"accounts": b.journal_accounts, "lines": JOURNAL_LINES}


def journal(run: PayrollRun) -> list[tuple[str, int, int]]:
    """(line, debit, credit) for the whole payroll; debits equal credits."""
    sums = dict.fromkeys(JOURNAL_LINES, 0)
    for s in run.slips:
        employer = sum(x["amount"] for x in s.lines or [] if x["kind"] == "employer")
        sums["salaries"] += s.gross
        sums["employer_contributions"] += employer
        sums["employer_payable"] += employer
        sums["net_pay"] += s.net
        for x in s.lines or []:
            if x["kind"] in ("tax", "deduction"):
                key = "income_tax" if x["code"] in INCOME_TAX else "social_security" if x["code"] in SOCIAL else "other_deductions"
                sums[key] += x["amount"]
    rows = [("salaries", sums["salaries"], 0), ("employer_contributions", sums["employer_contributions"], 0),
            ("net_pay", 0, sums["net_pay"]), ("income_tax", 0, sums["income_tax"]), ("social_security", 0, sums["social_security"]),
            ("other_deductions", 0, sums["other_deductions"]), ("employer_payable", 0, sums["employer_payable"])]
    debit, credit = sum(r[1] for r in rows), sum(r[2] for r in rows)
    if debit != credit:  # never expected: shown, not hidden
        rows.append(("difference", max(credit - debit, 0), max(debit - credit, 0)))
    return [r for r in rows if r[1] or r[2]]


def cost_centres(db: Session, run: PayrollRun) -> dict:
    """Each payslip's cost centre: its person's department's, else the nearest department above that has one."""
    depts = {d.id: d for d in db.scalars(select(Department).where(Department.org_id == run.org_id))}

    def centre(dept_id):
        seen = set()
        while dept_id is not None and dept_id in depts and dept_id not in seen:
            seen.add(dept_id)
            if depts[dept_id].cost_centre:
                return depts[dept_id].cost_centre
            dept_id = depts[dept_id].parent_id
        return ""

    people = {e.id: e.department_id for e in db.scalars(select(Employee).where(Employee.id.in_([s.employee_id for s in run.slips])))}
    return {s.id: centre(people.get(s.employee_id)) for s in run.slips}


def journal_by_centre(run: PayrollRun, centres: dict) -> list[tuple[str, int, int, str]]:
    """The journal with the expense lines (salaries, employer contributions) split by cost centre."""
    rows = []
    for key, debit, credit in journal(run):
        if key in ("salaries", "employer_contributions") and any(centres.values()):
            split: dict[str, int] = {}
            for s in run.slips:
                amount = s.gross if key == "salaries" else sum(x["amount"] for x in s.lines or [] if x["kind"] == "employer")
                split[centres.get(s.id, "")] = split.get(centres.get(s.id, ""), 0) + amount
            rows += [(key, amount, 0, c) for c, amount in sorted(split.items()) if amount]
        else:
            rows.append((key, debit, credit, ""))
    return rows


@router.get("/payroll/runs/{run_id}/journal.csv")
def journal_csv(run_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    run = _run(db, person, run_id)
    accounts = db.get(Business, person.org_id).journal_accounts or {}
    places = decimals(run.pay_group)
    out = io.StringIO()
    out.write("﻿")
    w = csv.writer(out)
    w.writerow(["date", "account", "description", "debit", "credit", "currency", "cost_centre"])
    for key, debit, credit, centre in journal_by_centre(run, cost_centres(db, run)):
        w.writerow([run.period_end.isoformat(), accounts.get(key, ""), f"{JOURNAL_LINES.get(key, 'Difference')} - {period_label(run)}",
                    _amount(debit, places) if debit else "", _amount(credit, places) if credit else "", run.pay_group.currency, centre])
    name = f"nezal-journal-{run.period_start:%Y-%m-%d}.csv"
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ---------- final pay and certificate of service ----------

def _daily_rate(monthly: int, business: Business) -> int:
    per_month = Decimal(len(business.working_days)) * Decimal(52) / Decimal(12)
    return int((Decimal(monthly) / per_month).quantize(Decimal(1), ROUND_HALF_UP))


def proposal(db: Session, person: Person, e: Employee, left_on: date) -> dict:
    """Unused annual leave earned this year (pro rata to the leaving day) and its pay at the daily rate."""
    business = db.get(Business, person.org_id)
    contract = current_contract(db, e.id, left_on) or current_contract(db, e.id)
    monthly = (monthly_salary(contract) if contract and contract.pay_basis == "salary" else 0) or 0
    annual = next((b for b in balances(db, person, e, left_on.year)
                   if b["leave_type_id"] in {str(t) for t in db.scalars(select(LeaveType.id).where(
                       LeaveType.org_id == person.org_id, LeaveType.is_annual.is_(True)))}), None)
    start = max(date(left_on.year, 1, 1), e.hire_date)
    share = Decimal((left_on - start).days + 1) / Decimal(366 if left_on.year % 4 == 0 else 365)
    earned = (Decimal(annual["entitled"] or 0) * share) if annual else Decimal(0)
    taken = Decimal(annual["taken"]) if annual else Decimal(0)
    unused = max(Decimal(0), (earned - taken)).quantize(Decimal("0.5"), ROUND_HALF_UP)
    rate = _daily_rate(monthly, business) if monthly else 0
    g = group_of(db, e)
    return {"left_on": left_on.isoformat(), "monthly_salary": monthly, "daily_rate": rate, "earned_days": float(earned.quantize(Decimal("0.1"))),
            "taken_days": float(taken), "unused_days": float(unused), "leave_pay": int((unused * rate).quantize(Decimal(1), ROUND_HALF_UP)),
            "currency": g.currency if g else "RWF", "decimals": decimals(g) if g else 0, "status": e.status}


@router.get("/employees/{employee_id}/final-pay")
def final_pay_proposal(employee_id: uuid.UUID, left_on: date, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    e = get_employee(db, person, employee_id)
    return proposal(db, person, e, left_on)


class FinalPayIn(BaseModel):
    left_on: date
    reason: str | None = Field(default=None, max_length=200)
    leave_pay: int = Field(default=0, ge=0, le=2_000_000_000)
    leave_days: float = Field(default=0, ge=0, le=366)
    notice_pay: int = Field(default=0, ge=0, le=2_000_000_000)
    other_pay: int = Field(default=0, ge=0, le=2_000_000_000)
    other_pay_note: str | None = Field(default=None, max_length=200)
    deduction: int = Field(default=0, ge=0, le=2_000_000_000)
    deduction_note: str | None = Field(default=None, max_length=200)


@router.post("/employees/{employee_id}/final-pay")
def settle(employee_id: uuid.UUID, data: FinalPayIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The person leaves on that day (if not already recorded) and their last payroll pays the leave not taken,
    notice and anything else agreed, and takes what they still owe. Taxes apply as on any pay."""
    e = get_employee(db, person, employee_id)
    if data.left_on < e.hire_date:
        raise problem(422, "left_before_hire", "left_on")
    g = group_of(db, e)
    if g is None:
        raise problem(409, "no_pay_group")
    month = data.left_on.replace(day=1)
    if db.scalar(select(PayrollRun.id).where(PayrollRun.pay_group_id == g.id, PayrollRun.status != "draft",
                                             PayrollRun.period_start <= data.left_on, PayrollRun.period_end >= data.left_on)):
        raise problem(409, "payroll_approved", "left_on")
    if e.status != "left":
        for c in db.scalars(select(Contract).where(Contract.employee_id == e.id)):
            if c.start_date > data.left_on:
                raise problem(409, "contract_after_leaving", "left_on")
            if c.end_date is None or c.end_date > data.left_on:
                c.end_date = data.left_on
        e.status, e.left_on, e.left_reason = "left", data.left_on, clean(data.reason)
        tell_left(db, e)
        checklists.start(db, e, "offboarding", who(person))  # the leaving checklists start by themselves
    made = []
    for amount, name, kind, note in (
            (data.leave_pay, "Unused leave pay", "earning", f"{data.leave_days:g} day(s) of annual leave not taken"),
            (data.notice_pay, "Notice pay", "earning", "Notice"),
            (data.other_pay, "Final pay - other", "earning", clean(data.other_pay_note) or "Agreed on leaving"),
            (data.deduction, "Final pay - owed", "deduction", clean(data.deduction_note) or "Owed on leaving")):
        if amount:
            item = ensure_item(db, g, name, kind)
            c = EmployeeCharge(org_id=person.org_id, employee_id=e.id, item_id=item.id, start_month=month, end_month=None,
                               amount=amount, note=note[:200], user_name=who(person))
            db.add(c)
            made.append({"component": name, "amount": amount, "note": note})
    db.commit()
    return {"left_on": data.left_on.isoformat(), "month": month.strftime("%Y-%m"), "charges": made}


@router.get("/employees/{employee_id}/certificate-of-service.pdf")
def certificate_of_service(employee_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Dates of employment and the jobs held; nothing about pay or reasons for leaving."""
    e = get_employee(db, person, employee_id)
    business = db.get(Business, person.org_id)
    contracts = db.scalars(select(Contract).where(Contract.employee_id == e.id).order_by(Contract.start_date)).all()
    end = e.left_on
    p = pdf.Page()
    navy, grey = (0.075, 0.125, 0.23), (0.4, 0.44, 0.52)
    p.color(*navy).text(60, 80, business.name, 16, bold=True)
    p.color(*grey).text(535, 80, f"{today():%d %B %Y}", 10, align="right")
    p.color(*navy).text(297.5, 160, "CERTIFICATE OF SERVICE", 20, bold=True, align="center")
    y = 220
    body = (f"We certify that {e.full_name}" + (f", national ID {e.national_id}," if e.national_id else "")
            + f" was employed by {business.name} from {e.hire_date:%d %B %Y}"
            + (f" to {end:%d %B %Y}." if end else ", and is still employed with us."))
    y = p.paragraph(60, y, body, 12, max_width=475, leading=1.5) + 14
    if contracts:
        p.color(*navy).text(60, y, "Positions held", 11, bold=True)
        y += 20
        for c in contracts:
            to = c.end_date if c.end_date and (end is None or c.end_date <= end) else end
            p.color(*navy).text(70, y, c.job_title or e.job_title or "Employee", 10)
            p.color(*grey).text(535, y, f"{c.start_date:%d %b %Y} – {to:%d %b %Y}" if to else f"{c.start_date:%d %b %Y} – today", 10, align="right")
            y += 16
    y += 20
    p.color(*navy)
    y = p.paragraph(60, y, "This certificate is given at the request of the person concerned, for whatever purpose it may serve.", 11,
                    max_width=475)
    p.color(*navy, stroke=True).line(60, y + 90, 260, y + 90, 0.8)
    p.color(*navy).text(60, y + 106, f"For {business.name}", 10)
    p.color(*grey).text(60, y + 120, who(person), 9)
    p.text(60, 800, f"Made with Nezal HR · {str(e.id)[:8].upper()}", 8)
    return Response(pdf.build([p], f"Certificate of service - {e.full_name}"), media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="certificate-of-service-{(e.code or "employee").lower()}.pdf"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
