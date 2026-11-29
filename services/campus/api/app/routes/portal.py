"""The student portal (/api/student): each student signs in with their own Nezal account.

The registrar's office gives a student their account (an email invites them to set a password); it is a student
member of the university on the Nezal account site: Campus only, never counted in the bill. Signed in, the
student is found by the email on their record. They see their fees and payments (and receipts), report a payment
they made (bank slip or Mobile Money, with the slip; finance confirms it), register for a teaching period when the
university allows it and their fees are cleared, and see their published results.
"""

import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import admissions, attendance, fees, files, results
from ..auth import Person, current_person
from ..models import (AcademicYear, Adjustment, Business, ClassSlot, Invoice, Module, Payment, Period, Registration, Student, Transcript,
                      TranscriptRequest)
from .api import clean, problem, tenant_db
from .registration import offered

router = APIRouter(prefix="/api/student")


def current_student(person: Person = Depends(current_person), db: Session = Depends(tenant_db)) -> Iterator[tuple[Session, Student]]:
    """The student record of the signed-in student account (by its email)."""
    if person.app_role != "student":
        raise problem(403, "students_only")
    b = db.get(Business, person.org_id)
    rows = list(db.scalars(select(Student).where(func.lower(Student.email) == person.email.lower())
                           .order_by((Student.status == "active").desc(), Student.created_at.desc())))
    if b is None or not b.portal_enabled or not rows or rows[0].status == "withdrawn":
        raise problem(403, "no_student_record")
    yield db, rows[0]


def _year(db: Session, year_id: uuid.UUID | None = None) -> AcademicYear | None:
    if year_id:
        return db.get(AcademicYear, year_id)
    return db.scalar(select(AcademicYear).order_by(AcademicYear.is_current.desc(), AcademicYear.starts_on.desc()).limit(1))


def _payment_out(p: Payment) -> dict:
    return {"id": str(p.id), "amount": fees.text(p.amount), "method": p.method, "reference": p.reference,
            "paid_on": p.paid_on.isoformat(), "status": p.status, "note": p.note if p.status == "rejected" else None,
            "receipt_number": p.receipt_number, "has_slip": p.slip_name is not None}


@router.get("/me")
def me(who=Depends(current_student)):
    db, s = who
    b = db.get(Business, s.org_id)
    y = _year(db)
    account = None
    invoices, payments = [], []
    if y:
        account = fees.account_out(fees.account(db, s.id, y.id), b.clearance_percent, b.currency)
        invoices = [{"number": i.number, "lines": i.lines, "total": fees.text(i.total),
                     "due_on": i.due_on.isoformat() if i.due_on else None}
                    for i in db.scalars(select(Invoice).where(Invoice.student_id == s.id, Invoice.year_id == y.id,
                                                              Invoice.status == "issued").order_by(Invoice.created_at))]
        payments = [_payment_out(p) for p in db.scalars(select(Payment).where(Payment.student_id == s.id, Payment.year_id == y.id)
                                                        .order_by(Payment.paid_on.desc()))]
    return {"university": b.name, "self_registration": b.self_registration,
            "student": {"name": s.full_name, "first_name": s.first_name, "reg_number": s.reg_number, "email": s.email,
                        "programme": s.programme.name, "programme_code": s.programme.code, "study_year": s.study_year,
                        "status": s.status, "sponsor": s.sponsor},
            "year": {"id": str(y.id), "name": y.name} if y else None, "account": account, "invoices": invoices,
            "payments": payments, "how_to_pay": b.payment_instructions}


class ReportIn(BaseModel):
    amount: str = Field(max_length=20)
    method: Literal["bank_slip", "mobile_money"]
    reference: str = Field(min_length=3, max_length=80)
    paid_on: date


@router.post("/payments", status_code=201)
def report_payment(data: ReportIn, who=Depends(current_student)):
    """A payment the student made: it waits for finance to see the money and confirm it."""
    db, s = who
    b = db.get(Business, s.org_id)
    y = _year(db)
    if y is None:
        raise problem(409, "no_year")
    try:
        amount = fees.money(data.amount)
    except fees.Invalid as exc:
        raise problem(422, str(exc), "amount") from None
    if data.paid_on > admissions.today_of(b) or data.paid_on < admissions.today_of(b) - timedelta(days=366):
        raise problem(422, "paid_on_invalid", "paid_on")
    reference = clean(data.reference)
    if db.scalar(select(Payment.id).where(Payment.method == data.method, func.upper(Payment.reference) == reference.upper(),
                                          Payment.status != "rejected").limit(1)):
        raise problem(409, "duplicate_reference", "reference")
    waiting = db.scalar(select(func.count()).select_from(Payment).where(Payment.student_id == s.id, Payment.status == "pending",
                                                                        Payment.source == "portal"))
    if waiting >= 10:
        raise problem(429, "too_many_requests")
    p = Payment(org_id=s.org_id, student_id=s.id, year_id=y.id, amount=amount, method=data.method, reference=reference,
                paid_on=data.paid_on, status="pending", source="portal", recorded_by=f"{s.full_name} (student)"[:120])
    db.add(p)
    db.commit()
    return _payment_out(p)


@router.put("/payments/{payment_id}/slip")
async def attach_slip(payment_id: uuid.UUID, request: Request, who=Depends(current_student)):
    db, s = who
    p = db.get(Payment, payment_id)
    if p is None or p.student_id != s.id or p.status != "pending":
        raise problem(404, "not_found")
    if int(request.headers.get("content-length") or 0) > files.MAX_BYTES:
        raise problem(413, "file_too_big")
    data = await request.body()
    name, content_type = files.check(unquote(request.headers.get("x-file-name") or ""), data)
    p.slip_name, p.slip_type, p.slip_data = name, content_type, data
    db.commit()
    return _payment_out(p)


@router.get("/payments/{payment_id}/receipt")
def my_receipt(payment_id: uuid.UUID, who=Depends(current_student)):
    db, s = who
    p = db.get(Payment, payment_id)
    if p is None or p.student_id != s.id or p.status != "confirmed":
        raise problem(404, "not_found")
    b = db.get(Business, s.org_id)
    acc = fees.account(db, s.id, p.year_id)
    return {"university": b.name, "currency": b.currency, "programme": s.programme.name, "balance": fees.text(acc["balance"]),
            "payment": {**_payment_out(p), "student": s.full_name, "reg_number": s.reg_number, "year": p.year.name,
                        "confirmed_by": p.confirmed_by}}


# ---------- registration ----------

def _open_periods(db: Session, b: Business) -> list[Period]:
    today = admissions.today_of(b)
    y = _year(db)
    if y is None:
        return []
    return [p for p in y.periods if p.ends_on >= today]


@router.get("/registration")
def my_registration(who=Depends(current_student)):
    db, s = who
    b = db.get(Business, s.org_id)
    out = []
    for period in _open_periods(db, b):
        r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
        acc = fees.account(db, s.id, period.year_id)
        out.append({"period": {"id": str(period.id), "name": period.name, "starts_on": period.starts_on.isoformat(),
                               "ends_on": period.ends_on.isoformat()},
                    "modules": [{"id": str(i.module_id), "code": i.module.code, "title": i.module.title,
                                 "credits": i.module.credits, "kind": i.kind}
                                for i in sorted(offered(db, period, s.programme_id, s.study_year),
                                                key=lambda i: (i.kind != "core", i.module.code))],
                    "cleared": fees.is_cleared(acc, b.clearance_percent), "clearance_percent": b.clearance_percent,
                    "registration": {"status": r.status, "modules": r.modules,
                                     "note": r.override_reason if r.status == "cancelled" else None} if r else None})
    return {"self_registration": b.self_registration and s.status == "active", "periods": out}


class RegisterIn(BaseModel):
    electives: list[uuid.UUID] = Field(default_factory=list, max_length=40)


@router.put("/registration/{period_id}")
def register_myself(period_id: uuid.UUID, data: RegisterIn, who=Depends(current_student)):
    db, s = who
    b = db.get(Business, s.org_id)
    if not b.self_registration or s.status != "active":
        raise problem(403, "self_registration_off")
    period = next((p for p in _open_periods(db, b) if p.id == period_id), None)
    if period is None:
        raise problem(404, "not_found")
    if not fees.is_cleared(fees.account(db, s.id, period.year_id), b.clearance_percent):
        raise problem(409, "not_cleared")
    items = offered(db, period, s.programme_id, s.study_year)
    electives = {i.module_id for i in items if i.kind == "elective"}
    if any(e not in electives for e in data.electives):
        raise problem(422, "not_an_elective", "electives")
    if not items:
        raise problem(409, "no_core_modules")
    r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
    if r is None:
        r = Registration(org_id=s.org_id, student_id=s.id, period_id=period.id)
        db.add(r)
    # Waits for the head of department when the university asks for that (an approved one stays approved).
    status = "registered" if not b.registration_approval or r.status == "registered" else "requested"
    r.programme_id, r.study_year, r.status, r.cleared, r.override_reason = s.programme_id, s.study_year, status, True, None
    r.modules = [str(i.module_id) for i in items if i.kind == "core"] + [str(e) for e in dict.fromkeys(data.electives)]
    r.user_name = f"{s.full_name} (student)"[:120]
    db.commit()
    return my_registration((db, s))


@router.get("/results")
def my_results(who=Depends(current_student)):
    db, s = who
    return results.student_results(db, s)


@router.get("/timetable")
def my_timetable(who=Depends(current_student)):
    """The weekly classes of the modules the student is registered for, in teaching periods that have not ended."""
    from .timetable import week

    db, s = who
    today = admissions.today_of(db.get(Business, s.org_id))
    regs = db.scalars(select(Registration).join(Period, Period.id == Registration.period_id).where(
        Registration.student_id == s.id, Registration.status == "registered", Period.ends_on >= today)).all()
    slots = []
    for r in regs:
        ids = [uuid.UUID(m) for m in r.modules]
        if ids:
            slots += db.scalars(select(ClassSlot).where(ClassSlot.period_id == r.period_id, ClassSlot.module_id.in_(ids))
                                .order_by(ClassSlot.weekday, ClassSlot.starts_at)).all()
    return week(db, slots)


@router.get("/attendance")
def my_attendance(who=Depends(current_student)):
    """The student's attendance in each module they are registered for, most recent teaching period first."""
    db, s = who
    minimum = db.get(Business, s.org_id).min_attendance
    regs = db.scalars(select(Registration).join(Period, Period.id == Registration.period_id)
                      .where(Registration.student_id == s.id, Registration.status == "registered")
                      .order_by(Period.starts_on.desc()))
    out = []
    for r in regs:
        for mid in r.modules:
            module = db.get(Module, uuid.UUID(mid))
            if module is None:
                continue
            figures = attendance.rates(db, r.period_id, module.id, [s.id]).get(s.id)
            out.append({"period": r.period.name, "year": r.period.year.name, "code": module.code, "title": module.title,
                        **attendance.summary(figures, minimum)})
    return {"min_attendance": minimum, "modules": out}



# ---------- official transcripts ----------

class TranscriptAsk(BaseModel):
    purpose: str = Field(min_length=3, max_length=300)
    copies: int = Field(default=1, ge=1, le=5)


def _request_out(db: Session, r: TranscriptRequest) -> dict:
    t = db.get(Transcript, r.transcript_id) if r.transcript_id else None
    return {"id": str(r.id), "purpose": r.purpose, "copies": r.copies, "status": r.status, "note": r.note,
            "fee": fees.text(r.fee) if r.fee else None, "created_at": r.created_at.isoformat(),
            "transcript": {"id": str(t.id), "code": t.code, "revoked": t.revoked} if t else None}


@router.get("/transcript-requests")
def my_transcript_requests(who=Depends(current_student)):
    db, s = who
    b = db.get(Business, s.org_id)
    rows = db.scalars(select(TranscriptRequest).where(TranscriptRequest.student_id == s.id)
                      .order_by(TranscriptRequest.created_at.desc()))
    return {"fee": fees.text(b.transcript_fee) if b.transcript_fee else None, "currency": b.currency,
            "requests": [_request_out(db, r) for r in rows]}


@router.post("/transcript-requests", status_code=201)
def ask_transcript(data: TranscriptAsk, who=Depends(current_student)):
    """An official transcript: the registrar's office issues it; the university's fee (if any) is charged now."""
    db, s = who
    b = db.get(Business, s.org_id)
    if db.scalar(select(TranscriptRequest.id).where(TranscriptRequest.student_id == s.id,
                                                    TranscriptRequest.status == "requested").limit(1)):
        raise problem(409, "request_open")
    if not results.student_results(db, s)["periods"]:
        raise problem(409, "no_results")
    r = TranscriptRequest(org_id=s.org_id, student_id=s.id, purpose=clean(data.purpose), copies=data.copies,
                          status="requested", fee=b.transcript_fee)
    db.add(r)
    db.flush()
    y = _year(db)
    if b.transcript_fee and y is not None:
        db.add(Adjustment(org_id=s.org_id, student_id=s.id, year_id=y.id, kind="charge", amount=b.transcript_fee * data.copies,
                          reason=f"Official transcript ({str(r.id)[:8]})", user_name=f"{s.full_name} (student)"[:120]))
        r.fee = b.transcript_fee * data.copies
    db.commit()
    return _request_out(db, r)


@router.get("/transcripts/{transcript_id}")
def my_transcript(transcript_id: uuid.UUID, who=Depends(current_student)):
    db, s = who
    t = db.get(Transcript, transcript_id)
    if t is None or t.student_id != s.id:
        raise problem(404, "not_found")
    from .marks import transcript_out
    return transcript_out(t)
