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

DEFAULT_COLOR = "#0b7a5c"
NAVY, GREY, RULE = (0.075, 0.125, 0.23), (0.4, 0.44, 0.52), (0.85, 0.87, 0.9)


def _rgb(hex_color: str | None) -> tuple[float, float, float]:
    h = (hex_color or DEFAULT_COLOR).lstrip("#")
    try:
        return tuple(int(h[k:k + 2], 16) / 255 for k in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return _rgb(DEFAULT_COLOR)


def _tint(c: tuple[float, float, float], amount: float = 0.9) -> tuple[float, float, float]:
    return tuple(x + (1 - x) * amount for x in c)  # type: ignore[return-value]


def _on(c: tuple[float, float, float]) -> tuple[float, float, float]:
    """White text on a dark colour, navy on a light one."""
    return (1, 1, 1) if 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] < 0.6 else NAVY


def year_to_date(db: Session, s: Payslip) -> dict:
    """This person's totals in this pay group from January to this period: approved payslips before it, plus this one."""
    run = s.run
    earlier = db.scalars(select(Payslip).join(PayrollRun, Payslip.run_id == PayrollRun.id).where(
        Payslip.org_id == s.org_id, Payslip.employee_id == s.employee_id, Payslip.id != s.id,
        PayrollRun.pay_group_id == run.pay_group_id, PayrollRun.status != "draft",
        PayrollRun.period_start >= run.period_start.replace(month=1, day=1),
        PayrollRun.period_start < run.period_start)).all()
    slips = [*earlier, s]

    def taken(x: Payslip) -> int:
        return sum(line["amount"] or 0 for line in x.lines or [] if line["kind"] in ("tax", "deduction"))
    return {"gross": sum(x.gross for x in slips), "taken": sum(taken(x) for x in slips), "net": sum(x.net for x in slips),
            "periods": len(slips)}


def payslip_pdf(db: Session, s: Payslip, business: Business | None = None) -> bytes:
    return pdf.build([payslip_page(db, s, business)], f"Payslip {period_label(s.run)} - {s.employee_name}")


def payslip_page(db: Session, s: Payslip, business: Business | None = None) -> pdf.Page:
    """One payslip, as a page (also used for all of a payroll's payslips in one file)."""
    run, g, e = s.run, s.run.pay_group, s.employee
    business = business or db.get(Business, s.org_id)
    design = business.payslip_design or {}
    brand = _rgb(design.get("color"))
    places, cur = decimals(g), g.currency
    p = pdf.Page()
    left, right, mid = 40, 555, 297.5

    # Header: logo and the company, then the period.
    x = left
    logo = business.payslip_logo
    size = pdf.jpeg_size(logo) if logo else None
    if size:
        w, h = size[0], size[1]
        scale = min(110 / w, 48 / h)
        p.image(left, 34, w * scale, h * scale, logo)
        x = left + w * scale + 12
    p.color(*NAVY).text(x, 52, business.name[:48], 16, bold=True)
    details = [design.get("address"), " · ".join(f"{label} {design[key]}" for key, label in (("tin", "TIN"), ("rssb", "RSSB"))
                                                if design.get(key)),
               " · ".join(design[k] for k in ("phone", "email") if design.get(k))]
    dy = 66
    for d in [d for d in details if d][:3]:
        p.color(*GREY).text(x, dy, d[:80], 8)
        dy += 11
    p.color(*brand).text(right, 50, "PAYSLIP", 16, bold=True, align="right")
    p.color(*NAVY).text(right, 66, period_label(run), 11, bold=True, align="right")
    p.color(*GREY).text(right, 78, f"{run.period_start:%d %b %Y} – {run.period_end:%d %b %Y}", 8, align="right")
    top = max(dy, 92) + 4
    p.color(*brand).rect(left, top, right - left, 2.5, fill=True)

    # The person.
    facts = [("Employee", s.employee_name), ("Code", s.employee_code or ""), ("Position", s.position_name or s.job_title or ""),
             ("Unit", s.unit or (e.department.name if e.department else "")), ("Level", s.level or ""),
             ("National ID", e.national_id or ""), ("RSSB number", e.rssb_number or ""),
             ("Days paid", f"{s.days_paid} of {s.days_in_month}"),
             ("Paid to", (f"{e.bank_name or ''} {e.bank_account}".strip() if e.bank_account else e.momo_number) or "")]
    facts = [f for f in facts if f[1]]
    rows = (len(facts) + 1) // 2
    box_top = top + 14
    p.color(0.965, 0.97, 0.98).rect(left, box_top, right - left, rows * 16 + 12, fill=True)
    y = box_top + 18
    for k, (label, value) in enumerate(facts):
        fx = left + 12 if k % 2 == 0 else mid + 12
        p.color(*GREY).text(fx, y, label, 7.5, bold=True)
        p.color(*NAVY).text(fx + 72, y, str(value)[:40], 9)
        if k % 2 == 1:
            y += 16
    y = box_top + rows * 16 + 12 + 22

    # Earnings | taxes and deductions, side by side.
    lines = s.lines or []
    earnings = [(line_name(x), x["amount"]) for x in lines if x["kind"] == "earning" and (x["amount"] or x["code"] == "basic")]
    yours = [(line_name(x) if x["code"] != "other_deductions" else (s.deduction_note or "Other deductions"), x["amount"])
             for x in lines if x["kind"] in ("tax", "deduction") and x["amount"]]
    employer = [(line_name(x), x["amount"]) for x in lines if x["kind"] == "employer" and x["amount"]]

    def column(x0: float, x1: float, title: str, rows_: list[tuple[str, int]], y0: float) -> float:
        p.color(*_tint(brand, 0.88)).rect(x0, y0, x1 - x0, 20, fill=True)
        p.color(*NAVY).text(x0 + 8, y0 + 13.5, title, 9.5, bold=True)
        p.color(*GREY).text(x1 - 8, y0 + 13.5, cur, 7.5, bold=True, align="right")
        yy = y0 + 34
        for name, amount in rows_:
            for n, part in enumerate(pdf.wrap(name, 8.5, x1 - x0 - 90)[:2]):
                p.color(*NAVY).text(x0 + 8, yy + n * 10, part, 8.5)
            p.text(x1 - 8, yy, _money(amount, places), 8.5, align="right")
            yy += 15 + (10 if pdf.width(name, 8.5) > x1 - x0 - 90 else 0)
        return yy

    col_top = y
    end = max(column(left, mid - 6, "Earnings", earnings, col_top), column(mid + 6, right, "Taxes and deductions", yours, col_top))
    end = max(end, col_top + 60)
    for x0, x1, label, total in ((left, mid - 6, "Gross pay", s.gross),
                                 (mid + 6, right, "Total taken", sum(amount for _, amount in yours))):
        p.color(*RULE, stroke=True).line(x0, end - 4, x1, end - 4, 0.8)
        p.color(*NAVY).text(x0 + 8, end + 10, label, 9.5, bold=True)
        p.text(x1 - 8, end + 10, _money(total, places), 9.5, bold=True, align="right")
    y = end + 30

    # Net pay.
    p.color(*brand).rect(left, y, right - left, 34, fill=True)
    p.color(*_on(brand)).text(left + 14, y + 21.5, "NET PAY", 12, bold=True)
    p.text(right - 14, y + 22, f"{_money(s.net, places)} {cur}", 15, bold=True, align="right")
    y += 56

    # Paid by the employer | year to date.
    ytd = year_to_date(db, s)
    ytd_rows = [("Gross pay", ytd["gross"]), ("Taxes and deductions", ytd["taken"]), ("Net pay", ytd["net"])]

    def small(x0: float, x1: float, title: str, rows_: list[tuple[str, int]], total: tuple[str, int] | None, y0: float) -> float:
        p.color(*NAVY).text(x0, y0, title, 9.5, bold=True)
        p.color(*RULE, stroke=True).line(x0, y0 + 5, x1, y0 + 5, 0.8)
        yy = y0 + 19
        for name, amount in rows_:
            p.color(*NAVY).text(x0 + 2, yy, name[:44], 8.5)
            p.text(x1, yy, _money(amount, places), 8.5, align="right")
            yy += 14
        if total:
            p.color(*NAVY).text(x0 + 2, yy + 2, total[0], 9, bold=True)
            p.text(x1, yy + 2, f"{_money(total[1], places)} {cur}", 9, bold=True, align="right")
            yy += 16
        return yy

    year = f"Year to date ({run.period_start:%Y}, {ytd['periods']} {'pay' if ytd['periods'] == 1 else 'pays'})"
    end_left = small(left, mid - 14, "Paid by the employer on top", employer, ("Cost to the employer", s.employer_cost),
                     y) if employer else y
    end_right = small(mid + 14, right, year, ytd_rows, None, y)
    y = max(end_left, end_right) + 30

    # Signature, footer.
    signer = design.get("signer_name") or ""
    title = design.get("signer_title") or ""
    if signer or title:
        y += 24
        p.color(*RULE, stroke=True).line(left, y, left + 190, y, 0.8)
        p.color(*NAVY).text(left, y + 13, signer[:40], 9, bold=True)
        p.color(*GREY).text(left, y + 25, title[:50], 8)
        p.color(*RULE, stroke=True).line(right - 190, y, right, y, 0.8)
        p.color(*GREY).text(right - 190, y + 13, "Employee", 8)
        y += 50
    if design.get("footer"):
        p.color(*GREY).paragraph(left, min(y, 780), design["footer"][:300], 8, max_width=right - left, align="center")
    mark = f"payslip {str(s.id)[:8].upper()} · {'approved' if run.status != 'draft' else 'DRAFT, not final'}"
    p.color(*GREY).text(mid, 808, mark if design.get("hide_brand") else f"Made with Nezal HR · {mark}", 7, align="center")
    return p


# ---------- how the company's payslips look ----------

class PayslipDesignIn(BaseModel):
    color: str = Field(default=DEFAULT_COLOR, pattern=r"^#[0-9a-fA-F]{6}$")
    address: str | None = Field(default=None, max_length=160)
    tin: str | None = Field(default=None, max_length=20)
    rssb: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=120)
    footer: str | None = Field(default=None, max_length=300)
    signer_name: str | None = Field(default=None, max_length=80)
    signer_title: str | None = Field(default=None, max_length=80)
    hide_brand: bool = False


def design_out(b: Business) -> dict:
    return {**PayslipDesignIn().model_dump(), **(b.payslip_design or {}), "has_logo": bool(b.payslip_logo)}


@router.get("/settings/payslip")
def get_payslip_design(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return design_out(db.get(Business, person.org_id))


@router.put("/settings/payslip")
def set_payslip_design(data: PayslipDesignIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Colour, company details, footer and signature on every payslip (old ones too, when downloaded again)."""
    if not person.can("settings"):
        raise problem(403, "forbidden")
    b = db.get(Business, person.org_id)
    design = {k: (clean(v) if isinstance(v, str) and k != "color" else v) for k, v in data.model_dump().items()}
    # The company's address, TIN, phone and email are shared by every Nezal application: changed here by an owner
    # or administrator only, and sent to the Nezal account, which passes them on.
    old = b.payslip_design or {}
    changed = {k: design.get(k) for k in ("address", "tin", "phone", "email") if design.get(k) != old.get(k)}
    if changed:
        if person.role not in ("owner", "admin"):
            raise problem(403, "company_owners_only")
        from ..events import record

        record(db, "hr.company.changed", b.id, by=person.email, **changed)
    b.payslip_design = design
    db.commit()
    return design_out(b)


class LogoIn(BaseModel):
    jpeg_base64: str = Field(max_length=400_000)  # the browser turns any picture into a JPEG of at most ~300 KB


@router.put("/settings/payslip/logo")
def set_payslip_logo(data: LogoIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    import base64
    import binascii
    if not person.can("settings"):
        raise problem(403, "forbidden")
    try:
        raw = base64.b64decode(data.jpeg_base64, validate=True)
    except (binascii.Error, ValueError):
        raise problem(422, "invalid", "jpeg_base64")
    if pdf.jpeg_size(raw) is None:
        raise problem(422, "not_a_jpeg", "jpeg_base64")
    b = db.get(Business, person.org_id)
    b.payslip_logo = raw
    db.commit()
    return design_out(b)


@router.delete("/settings/payslip/logo")
def delete_payslip_logo(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if not person.can("settings"):
        raise problem(403, "forbidden")
    b = db.get(Business, person.org_id)
    b.payslip_logo = None
    db.commit()
    return design_out(b)


@router.get("/settings/payslip/logo.jpg")
def payslip_logo(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    if not b.payslip_logo:
        raise problem(404, "not_found")
    return Response(b.payslip_logo, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})


@router.get("/settings/payslip/preview.pdf")
def payslip_preview(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The latest payslip with today's design, to see the look before anyone gets one."""
    if not person.can("pay"):
        raise problem(403, "forbidden")
    s = db.scalar(select(Payslip).join(PayrollRun, Payslip.run_id == PayrollRun.id).where(Payslip.org_id == person.org_id)
                  .order_by(PayrollRun.period_start.desc(), Payslip.employee_name).limit(1))
    if s is None:
        raise problem(404, "no_payslip")
    return Response(payslip_pdf(db, s), media_type="application/pdf", headers={
        "Content-Disposition": 'inline; filename="payslip-preview.pdf"', "Cache-Control": "private, no-store"})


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


@router.post("/payslips/{slip_id}/email")
def email_one_payslip(slip_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Email one person their payslip again (someone asks for an old month). Written in their history."""
    from ..models import ChangeLog
    if not person.can("pay"):
        raise problem(403, "forbidden")
    s = db.scalar(select(Payslip).where(Payslip.id == slip_id, Payslip.org_id == person.org_id))
    if s is None:
        raise problem(404, "not_found")
    run = s.run
    if run.status == "draft":
        raise problem(409, "approve_first")
    e = s.employee
    if not e.email:
        raise problem(422, "no_email")
    business = db.get(Business, person.org_id)
    if not business.emails_enabled:
        raise problem(409, "emails_off")
    name = f"payslip-{run.period_start:%Y-%m}.pdf"
    notify.queue(db, person.org_id, e.email, f"Your payslip: {period_label(run)}",
                 f"Hello {e.first_name},\n\nAs asked, here is your payslip for {period_label(run)}. Net pay: "
                 f"{_money(s.net, decimals(run.pay_group))} {run.pay_group.currency}.\n"
                 f"You can also see it in Nezal HR: {notify.link(business.slug, f'/payslips/{s.id}')}",
                 "payslip", f"payslip-again:{s.id}:{uuid.uuid4()}", attachments=[(name, payslip_pdf(db, s), "application/pdf")])
    db.add(ChangeLog(org_id=person.org_id, entity="payslip", entity_id=str(s.id), employee_id=e.id, action="emailed",
                     changes={"to": [None, e.email], "period": [None, period_label(run)]},
                     label=f"{period_label(run)} · {e.email}"[:200], user_name=who(person), user_email=person.email))
    db.commit()
    return {"sent": True, "to": e.email}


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
