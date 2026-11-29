"""Fees: what a student owes for an academic year, and whether they are cleared to register.

    owed = invoices issued + charges - scholarships, discounts and waivers - confirmed payments
    cleared when (confirmed payments + credits) >= clearance share x (invoices + charges), or nothing is billed.

Amounts are exact decimals with two places (some universities bill in US dollars as well as francs). A bank
statement is matched to students on their registration number, written in the description or reference.
"""

import csv
import io
import re
import uuid
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import CREDITS, Adjustment, Business, FeeStructure, Invoice, Payment, Student

CENT = Decimal("0.01")
MAX = Decimal("999999999999.99")


class Invalid(ValueError):
    pass


def money(value) -> Decimal:
    """A positive amount with at most two decimals: "150,000" and "150000.5" are fine; "-3", "abc" are not."""
    try:
        d = Decimal(str(value).replace(",", "").replace(" ", "").strip())
    except (InvalidOperation, ValueError):
        raise Invalid("amount_invalid") from None
    if not d.is_finite() or d <= 0 or d > MAX or d != d.quantize(CENT, rounding=ROUND_HALF_UP):
        raise Invalid("amount_invalid")
    return d.quantize(CENT)


def text(d: Decimal | None) -> str:
    return f"{(d or Decimal(0)).quantize(CENT)}"


def check_lines(lines: list[dict]) -> tuple[list[dict], Decimal]:
    if not 1 <= len(lines) <= 30:
        raise Invalid("lines_count")
    out, total = [], Decimal(0)
    for line in lines:
        name = str(line.get("name") or "").strip()[:80]
        if not name:
            raise Invalid("line_invalid")
        amount = money(line.get("amount"))
        due = line.get("due_on") or None
        if due:
            try:
                due = date.fromisoformat(str(due)).isoformat()
            except ValueError:
                raise Invalid("line_invalid") from None
        out.append({"name": name, "amount": text(amount), "due_on": due})
        total += amount
    return out, total


def matches(structure: FeeStructure, student: Student) -> bool:
    return ((structure.programme_id is None or structure.programme_id == student.programme_id)
            and (structure.study_year is None or structure.study_year == student.study_year))


def bill(db: Session, structure: FeeStructure, business: Business, user: str) -> int:
    """Invoices for every active student the structure is for, who does not have one from it yet."""
    lines, total = check_lines(structure.lines)
    have = set(db.scalars(select(Invoice.student_id).where(Invoice.structure_id == structure.id)))
    query = select(Student).where(Student.status == "active")
    if structure.programme_id:
        query = query.where(Student.programme_id == structure.programme_id)
    if structure.study_year:
        query = query.where(Student.study_year == structure.study_year)
    dues = [line["due_on"] for line in lines if line["due_on"]]
    count = 0
    for student in db.scalars(query.order_by(Student.reg_number)):
        if student.id in have:
            continue
        business.invoice_seq += 1
        db.add(Invoice(org_id=business.id, number=f"INV-{structure.year.starts_on.year}-{business.invoice_seq:05d}",
                       student_id=student.id, year_id=structure.year_id, structure_id=structure.id, lines=lines,
                       total=total, due_on=min(dues) if dues else None, status="issued", user_name=user))
        count += 1
    return count


def account(db: Session, student_id: uuid.UUID, year_id: uuid.UUID) -> dict:
    billed = db.scalar(select(func.coalesce(func.sum(Invoice.total), 0)).where(
        Invoice.student_id == student_id, Invoice.year_id == year_id, Invoice.status == "issued")) or Decimal(0)
    adjustments = db.execute(select(Adjustment.kind, func.sum(Adjustment.amount)).where(
        Adjustment.student_id == student_id, Adjustment.year_id == year_id).group_by(Adjustment.kind)).all()
    charges = sum((a for k, a in adjustments if k == "charge"), Decimal(0))
    credits = sum((a for k, a in adjustments if k in CREDITS), Decimal(0))
    paid = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.student_id == student_id, Payment.year_id == year_id, Payment.status == "confirmed")) or Decimal(0)
    pending = db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.student_id == student_id, Payment.year_id == year_id, Payment.status == "pending")) or Decimal(0)
    due = Decimal(billed) + charges
    covered = Decimal(paid) + credits
    return {"billed": Decimal(billed), "charges": charges, "credits": credits, "paid": Decimal(paid),
            "pending": Decimal(pending), "balance": due - covered, "due": due, "covered": covered}


def instalments(db: Session, student_id: uuid.UUID, year_id: uuid.UUID) -> list[tuple[date, Decimal]]:
    """What the student should have paid by each due date of their invoices (a running total). Lines without
    their own date are due on the invoice's date; with neither, they have no deadline."""
    per_day: dict[date, Decimal] = {}
    for inv in db.scalars(select(Invoice).where(Invoice.student_id == student_id, Invoice.year_id == year_id,
                                                Invoice.status == "issued")):
        for line in inv.lines:
            day = date.fromisoformat(line["due_on"]) if line.get("due_on") else inv.due_on
            if day is not None:
                per_day[day] = per_day.get(day, Decimal(0)) + money(line["amount"])
    out, running = [], Decimal(0)
    for day in sorted(per_day):
        running += per_day[day]
        out.append((day, running))
    return out


def late_charge(business: Business, overdue: Decimal) -> Decimal | None:
    """The university's charge for one missed instalment: a fixed amount, or a share of what is overdue."""
    if not business.late_penalty_kind or not business.late_penalty_value or overdue <= 0:
        return None
    if business.late_penalty_kind == "fixed":
        return business.late_penalty_value
    return (overdue * business.late_penalty_value / 100).quantize(CENT, ROUND_HALF_UP)


def late_charges(db: Session, business: Business, year_id: uuid.UUID, today: date) -> list[dict]:
    """Late payment charges not made yet: one per student and missed instalment (its due date plus the grace days
    has passed and what was due by then is not covered by confirmed payments and credits)."""
    if not business.late_penalty_kind:
        return []
    charged = {(a.student_id, a.penalty_for) for a in db.scalars(select(Adjustment).where(
        Adjustment.year_id == year_id, Adjustment.penalty_for.is_not(None)))}
    students = db.scalars(select(Student).join(Invoice, Invoice.student_id == Student.id).where(
        Invoice.year_id == year_id, Invoice.status == "issued").distinct().order_by(Student.reg_number)).all()
    out = []
    for st in students:
        acc = account(db, st.id, year_id)
        for day, should in instalments(db, st.id, year_id):
            if (day - today).days + business.late_grace_days >= 0 or (st.id, day) in charged:
                continue
            overdue = should - acc["covered"]
            amount = late_charge(business, overdue)
            if amount:
                out.append({"student": st, "due_on": day, "overdue": overdue, "amount": amount})
    return out


def is_cleared(acc: dict, percent: int) -> bool:
    if acc["due"] <= 0:
        return True
    return acc["covered"] * 100 >= acc["due"] * percent


def account_out(acc: dict, percent: int, currency: str) -> dict:
    return {**{k: text(v) for k, v in acc.items()}, "cleared": is_cleared(acc, percent), "clearance_percent": percent,
            "currency": currency}


def next_receipt(business: Business, year: int) -> str:
    business.receipt_seq += 1
    return f"RCT-{year}-{business.receipt_seq:05d}"


# ---------- bank statements ----------

DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%m/%d/%Y")
COLUMN_NAMES = {
    "date": ("date", "value date", "transaction date", "booking date", "paid on"),
    "amount": ("amount", "credit", "credit amount", "deposit", "montant", "amount (credit)"),
    "reference": ("reference", "ref", "transaction id", "transaction reference", "bank reference"),
    "description": ("description", "narration", "details", "remarks", "libellé", "particulars", "memo"),
}


def parse_date(value: str) -> date | None:
    value = value.strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def read_statement(raw: str) -> list[dict]:
    """The credit rows of a statement saved as CSV: [{"row", "date", "amount", "reference", "description", "problem"}]."""
    reader = csv.DictReader(io.StringIO(raw))
    if not reader.fieldnames:
        raise Invalid("statement_columns")
    names = {(f or "").strip().lower(): f for f in reader.fieldnames}
    found = {key: next((names[n] for n in options if n in names), None) for key, options in COLUMN_NAMES.items()}
    if not found["date"] or not found["amount"] or not (found["reference"] or found["description"]):
        raise Invalid("statement_columns")
    rows = []
    for number, r in enumerate(reader, start=2):
        if not any((v or "").strip() for v in r.values()):
            continue
        amount_text = (r.get(found["amount"]) or "").strip()
        row = {"row": number, "reference": (r.get(found["reference"]) or "").strip()[:80] if found["reference"] else "",
               "description": (r.get(found["description"]) or "").strip()[:300] if found["description"] else "",
               "date": None, "amount": None, "problem": None}
        if not amount_text or amount_text.startswith("-"):
            continue  # money going out, or an empty credit column
        try:
            row["amount"] = money(amount_text)
        except Invalid:
            row["problem"] = "amount_invalid"
        row["date"] = parse_date(r.get(found["date"]) or "")
        if row["date"] is None and not row["problem"]:
            row["problem"] = "date_invalid"
        rows.append(row)
    return rows


def find_reg_number(text_: str, numbers: dict[str, uuid.UUID]) -> uuid.UUID | None:
    """The one student whose registration number is written in this text, as a word of its own (none when two
    different students' numbers are). numbers: upper-case registration number -> student id."""
    hits = {numbers[t] for t in TOKEN.findall(text_.upper()) if t in numbers}
    return hits.pop() if len(hits) == 1 else None


TOKEN = re.compile(r"[A-Z0-9](?:[A-Z0-9/._-]*[A-Z0-9])?")
