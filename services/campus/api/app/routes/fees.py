"""/api/fees: finance (Campus managers).

Fee structures say what students pay in an academic year; billing makes each matching student's invoice.
Payments come in three ways: recorded by hand from a bank slip or a Mobile Money reference (pending until
confirmed), or from a bank statement (CSV) matched on registration numbers. Confirmed payments get a receipt.
Scholarships, discounts and waivers lower what a student owes; charges raise it.
"""

import uuid
from datetime import date
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, undefer

from .. import admissions, fees, files, notify
from ..auth import Person
from ..models import (CREDITS, AcademicYear, Adjustment, Business, FeeStructure, Invoice, Payment, Programme, Student,
                      utcnow)
from .offices import finance_office
from .api import clean, problem, tenant_db, who

router = APIRouter(prefix="/api/fees")


def _get(db: Session, person: Person, model, item_id: uuid.UUID):
    item = db.get(model, item_id)
    if item is None or item.org_id != person.org_id:
        raise problem(404, "not_found")
    return item


def current_year(db: Session, person: Person, year_id: uuid.UUID | None = None) -> AcademicYear:
    if year_id:
        return _get(db, person, AcademicYear, year_id)
    y = db.scalar(select(AcademicYear).where(AcademicYear.org_id == person.org_id)
                  .order_by(AcademicYear.is_current.desc(), AcademicYear.starts_on.desc()).limit(1))
    if y is None:
        raise problem(409, "no_year")
    return y


def _money(value, field: str = "amount"):
    try:
        return fees.money(value)
    except fees.Invalid as exc:
        raise problem(422, str(exc), field) from None


# ---------- settings ----------

class SettingsIn(BaseModel):
    """Fields left out keep their value."""
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    clearance_percent: int = Field(ge=0, le=100)
    payment_instructions: str | None = Field(default=None, max_length=2000)
    late_penalty_kind: Literal["fixed", "percent"] | None = None
    late_penalty_value: str | None = Field(default=None, max_length=20)
    late_grace_days: int = Field(default=0, ge=0, le=365)
    resit_fee: str | None = Field(default=None, max_length=20)


def _optional_money(value: str | None, field: str):
    return _money(value, field) if value and value.strip() not in ("", "0") else None


@router.get("/settings")
def get_fee_settings(person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    return {"currency": b.currency, "clearance_percent": b.clearance_percent, "payment_instructions": b.payment_instructions,
            "late_penalty_kind": b.late_penalty_kind,
            "late_penalty_value": fees.text(b.late_penalty_value) if b.late_penalty_value else None,
            "late_grace_days": b.late_grace_days, "resit_fee": fees.text(b.resit_fee) if b.resit_fee else None}


@router.put("/settings")
def save_fee_settings(data: SettingsIn, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    given = data.model_fields_set
    b.currency, b.clearance_percent = data.currency, data.clearance_percent
    if "payment_instructions" in given:
        b.payment_instructions = (data.payment_instructions or "").strip() or None
    if given & {"late_penalty_kind", "late_penalty_value"}:
        value = _optional_money(data.late_penalty_value, "late_penalty_value")
        if data.late_penalty_kind == "percent" and value is not None and value > 100:
            raise problem(422, "percent_too_high", "late_penalty_value")
        if data.late_penalty_kind and value is None:
            raise problem(422, "amount_required", "late_penalty_value")
        b.late_penalty_kind, b.late_penalty_value = data.late_penalty_kind, value if data.late_penalty_kind else None
    if "late_grace_days" in given:
        b.late_grace_days = data.late_grace_days
    if "resit_fee" in given:
        b.resit_fee = _optional_money(data.resit_fee, "resit_fee")
    db.commit()
    return get_fee_settings(person, db)


# ---------- late payment charges ----------

def _late_out(c: dict, currency: str) -> dict:
    st = c["student"]
    return {"student_id": str(st.id), "reg_number": st.reg_number, "name": st.full_name, "due_on": c["due_on"].isoformat(),
            "overdue": fees.text(c["overdue"]), "amount": fees.text(c["amount"]), "currency": currency}


@router.get("/late-charges")
def preview_late_charges(year_id: uuid.UUID | None = None, person: Person = Depends(finance_office),
                         db: Session = Depends(tenant_db)):
    """The late payment charges the university's rule makes today, not made yet: for finance to look at first."""
    b, y = db.get(Business, person.org_id), current_year(db, person, year_id)
    found = fees.late_charges(db, b, y.id, admissions.today_of(b))
    return {"year": {"id": str(y.id), "name": y.name}, "rule": b.late_penalty_kind is not None,
            "charges": [_late_out(c, b.currency) for c in found]}


class LateIn(BaseModel):
    year_id: uuid.UUID | None = None


@router.post("/late-charges")
def make_late_charges(data: LateIn, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    b, y = db.get(Business, person.org_id), current_year(db, person, data.year_id)
    found = fees.late_charges(db, b, y.id, admissions.today_of(b))
    for c in found:
        db.add(Adjustment(org_id=person.org_id, student_id=c["student"].id, year_id=y.id, kind="charge", amount=c["amount"],
                          reason=f"Late payment: instalment due {c['due_on'].isoformat()}", penalty_for=c["due_on"],
                          user_name=who(person)))
    db.commit()
    return {"charged": len(found)}


# ---------- fee structures and billing ----------

class StructureIn(BaseModel):
    year_id: uuid.UUID
    name: str = Field(min_length=1, max_length=80)
    programme_id: uuid.UUID | None = None
    study_year: int | None = Field(default=None, ge=1, le=10)
    lines: list[dict] = Field(min_length=1, max_length=30)
    is_active: bool = True


def structure_out(db: Session, s: FeeStructure) -> dict:
    billed = db.scalar(select(func.count()).select_from(Invoice).where(Invoice.structure_id == s.id, Invoice.status == "issued"))
    total = sum((fees.money(line["amount"]) for line in s.lines), fees.Decimal(0))
    return {"id": str(s.id), "year_id": str(s.year_id), "year": s.year.name, "name": s.name,
            "programme_id": str(s.programme_id) if s.programme_id else None,
            "programme": s.programme.code if s.programme else None, "study_year": s.study_year, "lines": s.lines,
            "total": fees.text(total), "is_active": s.is_active, "invoices": billed}


def _structure_values(db: Session, person: Person, data: StructureIn) -> dict:
    _get(db, person, AcademicYear, data.year_id)
    if data.programme_id:
        _get(db, person, Programme, data.programme_id)
    try:
        lines, _ = fees.check_lines(data.lines)
    except fees.Invalid as exc:
        raise problem(422, str(exc), "lines") from None
    return {"year_id": data.year_id, "name": clean(data.name), "programme_id": data.programme_id,
            "study_year": data.study_year, "lines": lines, "is_active": data.is_active}


def _commit(db: Session, field: str = "name") -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_exists", field) from None


@router.get("/structures")
def list_structures(year_id: uuid.UUID | None = None, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    query = select(FeeStructure).where(FeeStructure.org_id == person.org_id)
    if year_id:
        query = query.where(FeeStructure.year_id == year_id)
    return [structure_out(db, s) for s in db.scalars(query.order_by(FeeStructure.name))]


@router.post("/structures", status_code=201)
def create_structure(data: StructureIn, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    s = FeeStructure(org_id=person.org_id, **_structure_values(db, person, data))
    db.add(s)
    _commit(db)
    db.refresh(s)
    return structure_out(db, s)


@router.put("/structures/{structure_id}")
def update_structure(structure_id: uuid.UUID, data: StructureIn, person: Person = Depends(finance_office),
                     db: Session = Depends(tenant_db)):
    s = _get(db, person, FeeStructure, structure_id)
    values = _structure_values(db, person, data)
    if db.scalar(select(Invoice.id).where(Invoice.structure_id == s.id).limit(1)) and (
            values["year_id"] != s.year_id or values["programme_id"] != s.programme_id or values["study_year"] != s.study_year):
        raise problem(409, "structure_billed", "year_id")  # invoices were made: who it is for stays
    for key, value in values.items():
        setattr(s, key, value)
    _commit(db)
    db.refresh(s)
    return structure_out(db, s)


@router.post("/structures/{structure_id}/bill")
def bill_structure(structure_id: uuid.UUID, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    """Invoices for the active students this structure is for (students billed from it before are left alone;
    the lines of invoices already made do not change)."""
    s = _get(db, person, FeeStructure, structure_id)
    if not s.is_active:
        raise problem(409, "structure_inactive")
    count = fees.bill(db, s, db.get(Business, person.org_id), who(person))
    db.commit()
    return {"billed": count, "structure": structure_out(db, s)}


@router.post("/invoices/{invoice_id}/cancel")
def cancel_invoice(invoice_id: uuid.UUID, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    i = _get(db, person, Invoice, invoice_id)
    i.status = "cancelled"
    db.commit()
    return {"ok": True}


# ---------- overview ----------

@router.get("/overview")
def overview(year_id: uuid.UUID | None = None, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    """Billed, paid and owed for the year, per programme."""
    y = current_year(db, person, year_id)
    b = db.get(Business, person.org_id)

    def by_programme(query):
        return {pid: fees.Decimal(v or 0) for pid, v in db.execute(query).all()}

    billed = by_programme(select(Student.programme_id, func.sum(Invoice.total)).join(Student, Student.id == Invoice.student_id)
                          .where(Invoice.year_id == y.id, Invoice.status == "issued").group_by(Student.programme_id))
    paid = by_programme(select(Student.programme_id, func.sum(Payment.amount)).join(Student, Student.id == Payment.student_id)
                        .where(Payment.year_id == y.id, Payment.status == "confirmed").group_by(Student.programme_id))
    charges = by_programme(select(Student.programme_id, func.sum(Adjustment.amount)).join(Student, Student.id == Adjustment.student_id)
                           .where(Adjustment.year_id == y.id, Adjustment.kind == "charge").group_by(Student.programme_id))
    credits = by_programme(select(Student.programme_id, func.sum(Adjustment.amount)).join(Student, Student.id == Adjustment.student_id)
                           .where(Adjustment.year_id == y.id, Adjustment.kind.in_(CREDITS)).group_by(Student.programme_id))
    pending = db.scalar(select(func.count()).select_from(Payment).where(Payment.year_id == y.id, Payment.status == "pending"))
    rows, totals = [], {"billed": fees.Decimal(0), "paid": fees.Decimal(0), "credits": fees.Decimal(0), "balance": fees.Decimal(0)}
    for p in db.scalars(select(Programme).where(Programme.org_id == person.org_id).order_by(Programme.code)):
        due = billed.get(p.id, 0) + charges.get(p.id, 0)
        row = {"billed": due, "paid": paid.get(p.id, fees.Decimal(0)), "credits": credits.get(p.id, fees.Decimal(0))}
        row["balance"] = row["billed"] - row["paid"] - row["credits"]
        if not any(row.values()):
            continue
        for k in totals:
            totals[k] += row[k]
        rows.append({"programme_id": str(p.id), "code": p.code, "name": p.name, **{k: fees.text(v) for k, v in row.items()}})
    return {"year": {"id": str(y.id), "name": y.name}, "currency": b.currency, "clearance_percent": b.clearance_percent,
            "totals": {k: fees.text(v) for k, v in totals.items()}, "pending_payments": pending, "programmes": rows}


# ---------- a student's account ----------

def payment_out(p: Payment) -> dict:
    return {"id": str(p.id), "student_id": str(p.student_id), "student": p.student.full_name,
            "reg_number": p.student.reg_number, "year_id": str(p.year_id), "year": p.year.name, "amount": fees.text(p.amount),
            "method": p.method, "reference": p.reference, "paid_on": p.paid_on.isoformat(), "status": p.status,
            "note": p.note, "source": p.source, "has_slip": p.slip_name is not None, "slip_name": p.slip_name,
            "receipt_number": p.receipt_number, "recorded_by": p.recorded_by, "confirmed_by": p.confirmed_by,
            "confirmed_at": p.confirmed_at.isoformat() if p.confirmed_at else None, "created_at": p.created_at.isoformat()}


def invoice_out(i: Invoice) -> dict:
    return {"id": str(i.id), "number": i.number, "lines": i.lines, "total": fees.text(i.total),
            "due_on": i.due_on.isoformat() if i.due_on else None, "status": i.status, "created_at": i.created_at.isoformat()}


@router.get("/students/{student_id}")
def student_account(student_id: uuid.UUID, year_id: uuid.UUID | None = None, person: Person = Depends(finance_office),
                    db: Session = Depends(tenant_db)):
    s = _get(db, person, Student, student_id)
    y = current_year(db, person, year_id)
    b = db.get(Business, person.org_id)
    invoices = db.scalars(select(Invoice).where(Invoice.student_id == s.id, Invoice.year_id == y.id).order_by(Invoice.created_at))
    payments = db.scalars(select(Payment).where(Payment.student_id == s.id, Payment.year_id == y.id).order_by(Payment.paid_on))
    adjustments = db.scalars(select(Adjustment).where(Adjustment.student_id == s.id, Adjustment.year_id == y.id)
                             .order_by(Adjustment.created_at))
    return {"student": {"id": str(s.id), "name": s.full_name, "reg_number": s.reg_number, "programme": s.programme.code,
                        "study_year": s.study_year, "sponsor": s.sponsor},
            "year": {"id": str(y.id), "name": y.name},
            "account": fees.account_out(fees.account(db, s.id, y.id), b.clearance_percent, b.currency),
            "invoices": [invoice_out(i) for i in invoices], "payments": [payment_out(p) for p in payments],
            "adjustments": [{"id": str(a.id), "kind": a.kind, "amount": fees.text(a.amount), "reason": a.reason,
                             "user_name": a.user_name, "created_at": a.created_at.isoformat()} for a in adjustments]}


class AdjustmentIn(BaseModel):
    student_id: uuid.UUID
    year_id: uuid.UUID | None = None
    kind: Literal["scholarship", "discount", "waiver", "charge"]
    amount: str = Field(max_length=20)
    reason: str = Field(min_length=1, max_length=300)


@router.post("/adjustments", status_code=201)
def add_adjustment(data: AdjustmentIn, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    s = _get(db, person, Student, data.student_id)
    y = current_year(db, person, data.year_id)
    db.add(Adjustment(org_id=person.org_id, student_id=s.id, year_id=y.id, kind=data.kind, amount=_money(data.amount),
                      reason=clean(data.reason), user_name=who(person)))
    db.commit()
    return student_account(s.id, y.id, person, db)


@router.delete("/adjustments/{adjustment_id}")
def remove_adjustment(adjustment_id: uuid.UUID, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    a = _get(db, person, Adjustment, adjustment_id)
    student_id, year_id = a.student_id, a.year_id
    db.delete(a)
    db.commit()
    return student_account(student_id, year_id, person, db)


# ---------- payments ----------

class PaymentIn(BaseModel):
    student_id: uuid.UUID
    year_id: uuid.UUID | None = None
    amount: str = Field(max_length=20)
    method: Literal["bank_slip", "mobile_money", "bank_transfer", "cash", "other"]
    reference: str | None = Field(default=None, max_length=80)
    paid_on: date
    note: str | None = Field(default=None, max_length=500)


def _duplicate(db: Session, method: str, reference: str | None, leave_out: uuid.UUID | None = None) -> bool:
    if not reference:
        return False
    query = select(Payment.id).where(Payment.method == method, func.upper(Payment.reference) == reference.upper(),
                                     Payment.status != "rejected")
    if leave_out:
        query = query.where(Payment.id != leave_out)
    return db.scalar(query.limit(1)) is not None


@router.post("/payments", status_code=201)
def record_payment(data: PaymentIn, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    """A payment from a slip or a Mobile Money message: pending until finance confirms it (against the bank or
    Mobile Money account)."""
    s = _get(db, person, Student, data.student_id)
    y = current_year(db, person, data.year_id)
    reference = clean(data.reference)
    if data.method in ("bank_slip", "mobile_money", "bank_transfer") and not reference:
        raise problem(422, "reference_needed", "reference")
    if _duplicate(db, data.method, reference):
        raise problem(409, "duplicate_reference", "reference")
    if data.paid_on > admissions.today_of(db.get(Business, person.org_id)):
        raise problem(422, "paid_in_future", "paid_on")
    p = Payment(org_id=person.org_id, student_id=s.id, year_id=y.id, amount=_money(data.amount), method=data.method,
                reference=reference, paid_on=data.paid_on, status="pending", note=clean(data.note), source="manual",
                recorded_by=who(person))
    p.student, p.year = s, y
    db.add(p)
    db.commit()
    return payment_out(p)


@router.get("/payments")
def list_payments(status: str = "pending", year_id: uuid.UUID | None = None, q: str = "", page: int = 1,
                  person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    query = select(Payment).join(Student, Student.id == Payment.student_id).where(Payment.org_id == person.org_id)
    if status in ("pending", "confirmed", "rejected"):
        query = query.where(Payment.status == status)
    if year_id:
        query = query.where(Payment.year_id == year_id)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Payment.reference.ilike(like), Payment.receipt_number.ilike(like), Student.reg_number.ilike(like),
                                Student.first_name.ilike(like), Student.last_name.ilike(like)))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    size = 50
    rows = db.scalars(query.order_by(Payment.created_at.desc()).offset((max(page, 1) - 1) * size).limit(size))
    return {"total": total, "page": max(page, 1), "size": size, "items": [payment_out(p) for p in rows]}


@router.put("/payments/{payment_id}/slip")
async def attach_slip(payment_id: uuid.UUID, request: Request, person: Person = Depends(finance_office),
                      db: Session = Depends(tenant_db)):
    """The bank slip or a screenshot of the Mobile Money message: the request body, its name in X-File-Name."""
    p = _get(db, person, Payment, payment_id)
    if int(request.headers.get("content-length") or 0) > files.MAX_BYTES:
        raise problem(413, "file_too_big")
    data = await request.body()
    name, content_type = files.check(unquote(request.headers.get("x-file-name") or ""), data)
    p.slip_name, p.slip_type, p.slip_data = name, content_type, data
    db.commit()
    return payment_out(p)


@router.get("/payments/{payment_id}/slip")
def open_slip(payment_id: uuid.UUID, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    p = db.scalar(select(Payment).options(undefer(Payment.slip_data)).where(Payment.id == payment_id))
    if p is None or p.org_id != person.org_id or p.slip_data is None:
        raise problem(404, "not_found")
    return files.send(p.slip_name, p.slip_type, p.slip_data)


def _confirm(db: Session, business: Business, p: Payment, user: str, student: Student | None = None) -> None:
    p.status, p.confirmed_by, p.confirmed_at = "confirmed", user, utcnow()
    p.receipt_number = fees.next_receipt(business, p.paid_on.year)
    tell_student(db, business, student or p.student, p)


def tell_student(db: Session, business: Business, s: Student, p: Payment) -> None:
    """The student hears that a payment was confirmed (with its receipt number) or rejected (and why)."""
    amount = f"{fees.text(p.amount)} {business.currency}"
    portal = notify.link(business.slug, "/student")
    if p.status == "confirmed":
        subject = f"{business.name}: payment of {amount} received ({p.receipt_number})"
        body = (f"Hello {s.first_name},\n\nYour payment of {amount} paid on {p.paid_on.isoformat()} is confirmed. "
                f"Receipt {p.receipt_number}.\n\nSee your fees and receipts: {portal}")
    else:
        subject = f"{business.name}: payment of {amount} not confirmed"
        body = (f"Hello {s.first_name},\n\nThe payment of {amount} (reference {p.reference or '-'}) could not be confirmed: "
                f"{p.note or ''}\n\nPlease contact the finance office. {portal}")
    notify.queue(db, business.id, s.email, subject, body, f"payment_{p.status}", f"payment:{p.id}:{p.status}")


@router.post("/payments/{payment_id}/confirm")
def confirm_payment(payment_id: uuid.UUID, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    p = _get(db, person, Payment, payment_id)
    if p.status != "pending":
        raise problem(409, "payment_not_pending")
    _confirm(db, db.get(Business, person.org_id), p, who(person))
    db.commit()
    return payment_out(p)


class RejectIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/payments/{payment_id}/reject")
def reject_payment(payment_id: uuid.UUID, data: RejectIn, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    p = _get(db, person, Payment, payment_id)
    if p.status != "pending":
        raise problem(409, "payment_not_pending")
    p.status, p.note = "rejected", clean(data.note)
    p.confirmed_by, p.confirmed_at = who(person), utcnow()
    tell_student(db, db.get(Business, person.org_id), p.student, p)
    db.commit()
    return payment_out(p)


@router.get("/payments/{payment_id}/receipt")
def receipt(payment_id: uuid.UUID, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    p = _get(db, person, Payment, payment_id)
    if p.status != "confirmed":
        raise problem(409, "payment_not_confirmed")
    b = db.get(Business, person.org_id)
    acc = fees.account(db, p.student_id, p.year_id)
    return {"university": b.name, "currency": b.currency, "payment": payment_out(p),
            "programme": p.student.programme.name, "balance": fees.text(acc["balance"])}


# ---------- bank statements ----------

@router.post("/statement")
def import_statement(body: bytes = Body(..., media_type="text/plain", max_length=5_000_000), check_only: bool = True,
                     year_id: uuid.UUID | None = None, person: Person = Depends(finance_office), db: Session = Depends(tenant_db)):
    """A bank statement saved as CSV (columns named date, amount, and reference or description). Each credit whose
    text holds one student's registration number becomes a confirmed payment (bank transfer) with a receipt;
    the bank's reference keeps the same line from coming in twice. check_only shows what would happen."""
    try:
        raw = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise problem(422, "import_encoding", "csv") from None
    try:
        rows = fees.read_statement(raw)
    except fees.Invalid as exc:
        raise problem(422, str(exc), "csv") from None
    y = current_year(db, person, year_id)
    business = db.get(Business, person.org_id)
    numbers = {n.upper(): sid for n, sid in db.execute(select(Student.reg_number, Student.id)
                                                        .where(Student.org_id == person.org_id)).all()}
    names = {sid: (n, num) for sid, n, num in db.execute(select(Student.id, Student.first_name + " " + Student.last_name,
                                                                Student.reg_number).where(Student.org_id == person.org_id)).all()}
    seen, out, saved = set(), [], 0
    for r in rows:
        line = {"row": r["row"], "date": r["date"].isoformat() if r["date"] else None,
                "amount": fees.text(r["amount"]) if r["amount"] else None, "reference": r["reference"],
                "description": r["description"], "student": None, "reg_number": None, "result": r["problem"] or ""}
        if not line["result"]:
            sid = fees.find_reg_number(f"{r['reference']} {r['description']}", numbers)
            key = (r["reference"] or f"{r['date']}|{r['amount']}|{r['description']}").upper()
            if sid is None:
                line["result"] = "unmatched"
            elif key in seen or _duplicate(db, "bank_transfer", key[:80]):
                line["result"] = "already_in"
            else:
                seen.add(key)
                line["student"], line["reg_number"] = names[sid]
                line["result"] = "ready"
                if not check_only:
                    p = Payment(org_id=person.org_id, student_id=sid, year_id=y.id, amount=r["amount"], method="bank_transfer",
                                reference=key[:80], paid_on=r["date"], status="pending", source="statement",
                                note=r["description"][:500] or None, recorded_by=who(person))
                    db.add(p)
                    _confirm(db, business, p, who(person), db.get(Student, sid))
                    line["result"] = "saved"
                    saved += 1
        out.append(line)
    if check_only:
        db.rollback()
    else:
        db.commit()
    counts = {}
    for line in out:
        counts[line["result"]] = counts.get(line["result"], 0) + 1
    return {"year": y.name, "saved": saved, "counts": counts, "rows": out[:1000]}
