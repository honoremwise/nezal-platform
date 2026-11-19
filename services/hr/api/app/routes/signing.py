"""Documents to sign (a contract) or acknowledge (a policy), and the people's signatures.

HR writes the request (title, message, sign or acknowledge, due date), adds the file, chooses who (everyone,
with or without people who join later; or departments and people) and sends it. Each person opens the file,
ticks that they have read it, and types their full name. What proves it is kept: the name typed, the time,
the address and browser it came from, and the SHA-256 fingerprint of the exact file they saw. A signing record
(PDF) is added to their documents.

This is a simple electronic signature with an audit trail. Some documents may need more by law (e.g. a
qualified electronic signature or a signature on paper); that is for the company to decide.
"""

import hashlib
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify, pdf
from ..auth import Person, current_person, manager
from ..models import Business, Department, Document, Employee, SignDocument, Signature, utcnow
from .api import clean, my_employee, problem, tenant_db, today, who
from .learning import file_type

router = APIRouter(prefix="/api")
MAX_SIGN_FILE = 10_000_000


class SignDocumentIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    message: str | None = Field(default=None, max_length=2000)
    kind: Literal["sign", "acknowledge"] = "acknowledge"
    audience: Literal["everyone", "selected"] = "selected"
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    employee_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    include_new: bool = False
    due_date: date | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def doc_out(d: SignDocument, signatures: list[Signature] | None = None) -> dict:
    data = {"id": str(d.id), "title": d.title, "message": d.message, "kind": d.kind, "filename": d.filename,
            "content_type": d.content_type, "size": d.size, "sha256": d.sha256, "audience": d.audience,
            "department_ids": d.department_ids or [], "employee_ids": d.employee_ids or [], "include_new": d.include_new,
            "due_date": d.due_date.isoformat() if d.due_date else None, "status": d.status,
            "sent_on": d.sent_on.isoformat() if d.sent_on else None, "user_name": d.user_name}
    if signatures is not None:
        data["total"] = len(signatures)
        data["signed"] = sum(1 for s in signatures if s.status == "signed")
        data["declined"] = sum(1 for s in signatures if s.status == "declined")
    return data


def signature_out(s: Signature) -> dict:
    e = s.employee
    return {"id": str(s.id), "document_id": str(s.document_id), "employee_id": str(s.employee_id), "employee": e.full_name,
            "department": e.department.name if e.department else None, "status": s.status,
            "viewed_at": s.viewed_at.isoformat() if s.viewed_at else None, "signed_name": s.signed_name,
            "signed_at": s.signed_at.isoformat() if s.signed_at else None, "ip": s.ip,
            "decline_reason": s.decline_reason}


def get_doc(db: Session, person: Person, doc_id: uuid.UUID) -> SignDocument:
    d = db.scalar(select(SignDocument).where(SignDocument.id == doc_id, SignDocument.org_id == person.org_id))
    if d is None:
        raise problem(404, "not_found")
    return d


def wanted(db: Session, d: SignDocument) -> list[Employee]:
    people = db.scalars(select(Employee).where(Employee.org_id == d.org_id, Employee.status == "active")).all()
    if d.audience == "everyone":
        if d.include_new or d.sent_on is None:
            return list(people)
        return [p for p in people if p.hire_date <= d.sent_on]
    departments = {str(x) for x in d.department_ids or []}
    chosen = {str(x) for x in d.employee_ids or []}
    return [p for p in people if str(p.id) in chosen or (p.department_id and str(p.department_id) in departments)]


def sync(db: Session, d: SignDocument) -> list[Signature]:
    """While open, everyone the document is for has a signature to give (new joiners too, if chosen)."""
    have = {s.employee_id: s for s in db.scalars(select(Signature).where(Signature.document_id == d.id))}
    if d.status == "open":
        business = db.get(Business, d.org_id)
        for e in wanted(db, d):
            if e.id not in have:
                s = Signature(org_id=d.org_id, document_id=d.id, document=d, employee_id=e.id, employee=e, status="pending")
                db.add(s)
                db.flush()
                have[e.id] = s
                verb = "sign" if d.kind == "sign" else "read and acknowledge"
                due = f" Please do it by {d.due_date:%d %b %Y}." if d.due_date else ""
                notify.queue(db, d.org_id, e.email, f"Please {verb}: {d.title}",
                             f"Hello {e.first_name},\n\n{d.user_name} asks you to {verb} \"{d.title}\".{due}"
                             + (f"\n\n{d.message}" if d.message else "")
                             + f"\n\nOpen it here: {notify.link(business.slug, '/my-documents')}", "sign_request", f"sign-new:{s.id}")
    return list(have.values())


def _check(db: Session, person: Person, d: SignDocument, data: SignDocumentIn) -> None:
    if data.audience == "selected" and not data.department_ids and not data.employee_ids:
        raise problem(422, "required", "employee_ids")
    known = set(db.scalars(select(Department.id).where(Department.org_id == person.org_id)))
    if any(x not in known for x in data.department_ids):
        raise problem(404, "not_found", "department_ids")
    staff = set(db.scalars(select(Employee.id).where(Employee.org_id == person.org_id)))
    if any(x not in staff for x in data.employee_ids):
        raise problem(404, "not_found", "employee_ids")
    d.title, d.message, d.kind, d.due_date = data.title, clean(data.message), data.kind, data.due_date
    d.audience, d.include_new = data.audience, data.include_new
    d.department_ids = [str(x) for x in data.department_ids] if data.audience == "selected" else []
    d.employee_ids = [str(x) for x in data.employee_ids] if data.audience == "selected" else []


@router.get("/signing/documents")
def list_docs(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(SignDocument).where(SignDocument.org_id == person.org_id).order_by(SignDocument.created_at.desc())).all()
    out = [doc_out(d, sync(db, d)) for d in rows]
    db.commit()
    return out


@router.post("/signing/documents", status_code=201)
def create_doc(data: SignDocumentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = SignDocument(org_id=person.org_id, user_name=who(person), status="draft", size=0)
    _check(db, person, d, data)
    db.add(d)
    db.commit()
    return doc_out(d, [])


@router.put("/signing/documents/{doc_id}")
def update_doc(doc_id: uuid.UUID, data: SignDocumentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """While open, more people can be added; people already asked keep their request."""
    d = get_doc(db, person, doc_id)
    if d.status == "closed":
        raise problem(409, "document_closed")
    if d.status == "open" and data.kind != d.kind:
        raise problem(409, "document_sent", "kind")
    _check(db, person, d, data)
    out = doc_out(d, sync(db, d))
    db.commit()
    return out


@router.post("/signing/documents/{doc_id}/file")
async def add_file(doc_id: uuid.UUID, request: Request, filename: str = Query(default="document", max_length=200),
                   person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The file is the request body (PDF, Word, image; up to 10 MB). Only before it is sent: people sign one file."""
    d = get_doc(db, person, doc_id)
    if d.status != "draft":
        raise problem(409, "document_sent")
    raw = await request.body()
    if not raw:
        raise problem(422, "file_empty")
    if len(raw) > MAX_SIGN_FILE:
        raise problem(413, "file_too_big")
    content_type, ext = file_type(raw, filename)
    if content_type.startswith("video/"):
        raise problem(415, "file_type")
    stem = (filename.rsplit(".", 1)[0] if "." in filename else filename).strip()[:100] or "document"
    safe = "".join(ch for ch in stem if ch.isalnum() or ch in " ._-").strip(" .")
    d.filename = (safe or "document") + ext
    d.content_type, d.size, d.data, d.sha256 = content_type, len(raw), raw, hashlib.sha256(raw).hexdigest()
    db.commit()
    return doc_out(d, [])


@router.post("/signing/documents/{doc_id}/send")
def send_doc(doc_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = get_doc(db, person, doc_id)
    if d.status != "draft":
        raise problem(409, "document_sent")
    if not d.sha256:
        raise problem(422, "file_missing", "file")
    d.status, d.sent_on = "open", today()
    rows = sync(db, d)
    if not rows:
        raise problem(422, "nobody", "employee_ids")
    db.commit()
    return doc_detail(d.id, person, db)


@router.post("/signing/documents/{doc_id}/close")
def close_doc(doc_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = get_doc(db, person, doc_id)
    d.status = "closed"
    db.commit()
    return doc_out(d)


@router.delete("/signing/documents/{doc_id}", status_code=204)
def delete_doc(doc_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = get_doc(db, person, doc_id)
    if db.scalar(select(Signature.id).where(Signature.document_id == d.id, Signature.status == "signed").limit(1)):
        raise problem(409, "document_signed")  # signatures are proof: close it instead
    db.delete(d)
    db.commit()
    return Response(status_code=204)


@router.post("/signing/documents/{doc_id}/remind")
def remind(doc_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = get_doc(db, person, doc_id)
    business = db.get(Business, person.org_id)
    n = 0
    for s in sync(db, d):
        if s.status == "pending" and d.status == "open":
            n += notify.queue(db, d.org_id, s.employee.email, f"Reminder: {d.title}",
                              f"Hello {s.employee.first_name},\n\n\"{d.title}\" is still waiting for you.\n"
                              f"Open it here: {notify.link(business.slug, '/my-documents')}", "sign_reminder",
                              f"sign-remind:{s.id}:{today()}")
    db.commit()
    return {"reminded": n}


@router.get("/signing/documents/{doc_id}")
def doc_detail(doc_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = get_doc(db, person, doc_id)
    rows = sync(db, d)
    db.commit()
    data = doc_out(d, rows)
    data["signatures"] = [signature_out(s) for s in sorted(rows, key=lambda s: (s.status != "pending", s.employee.full_name))]
    return data


def _file_response(d: SignDocument, download: bool) -> Response:
    inline = d.content_type in ("application/pdf", "image/png", "image/jpeg") and not download
    return Response(d.data, media_type=d.content_type, headers={
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{d.filename}"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'; object-src 'self'"})


@router.get("/signing/documents/{doc_id}/file")
def doc_file(doc_id: uuid.UUID, download: bool = False, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    d = get_doc(db, person, doc_id)
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None or db.scalar(select(Signature.id).where(Signature.document_id == d.id, Signature.employee_id == mine.id)) is None:
            raise problem(404, "not_found")
    if not d.data:
        raise problem(404, "not_found")
    return _file_response(d, download)


# ---------- my documents to sign ----------

def my_signature(db: Session, person: Person, signature_id: uuid.UUID) -> Signature:
    mine = my_employee(db, person)
    s = db.scalar(select(Signature).where(Signature.id == signature_id, Signature.org_id == person.org_id))
    if s is None or mine is None or s.employee_id != mine.id:
        raise problem(404, "not_found")
    return s


@router.get("/me/signing")
def my_documents(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    mine = my_employee(db, person)
    if mine is None:
        return []
    for d in db.scalars(select(SignDocument).where(SignDocument.org_id == person.org_id, SignDocument.status == "open")):
        sync(db, d)
    db.commit()
    rows = db.scalars(select(Signature).join(SignDocument).where(Signature.employee_id == mine.id, SignDocument.status != "draft")
                      .order_by(Signature.created_at.desc())).all()
    order = {"pending": 0, "declined": 1, "signed": 2}
    rows = sorted(rows, key=lambda s: order[s.status])
    return [{**signature_out(s), "document": doc_out(s.document), "can_act": s.status == "pending" and s.document.status == "open",
             "overdue": s.status == "pending" and s.document.due_date is not None and s.document.due_date < today()} for s in rows]


@router.post("/me/signing/{signature_id}/viewed")
def viewed(signature_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = my_signature(db, person, signature_id)
    if s.viewed_at is None:
        s.viewed_at = utcnow()
        db.commit()
    return {"ok": True}


class SignIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    agree: bool


def _client(request: Request) -> tuple[str | None, str | None]:
    # The server runs behind the proxy with --proxy-headers, which puts the real address in request.client.
    ip = request.client.host if request.client else None
    return (ip or None), (request.headers.get("user-agent") or "")[:300] or None


def _same_name(typed: str, e: Employee) -> bool:
    norm = lambda t: " ".join(t.lower().split())  # noqa: E731
    return norm(typed) in {norm(e.full_name), norm(f"{e.last_name} {e.first_name}")}


@router.post("/me/signing/{signature_id}/sign")
def sign(signature_id: uuid.UUID, data: SignIn, request: Request, person: Person = Depends(current_person),
         db: Session = Depends(tenant_db)):
    s = my_signature(db, person, signature_id)
    d = s.document
    if d.status != "open":
        raise problem(409, "document_closed")
    if s.status != "pending":
        raise problem(409, "already_signed")
    if not data.agree:
        raise problem(422, "must_agree", "agree")
    if not _same_name(data.name, s.employee):
        raise problem(422, "name_mismatch", "name")  # type your full name as HR has it
    s.status, s.signed_name, s.signed_at, s.sha256 = "signed", " ".join(data.name.split()), utcnow(), d.sha256
    s.ip, s.user_agent = _client(request)
    s.viewed_at = s.viewed_at or s.signed_at
    record = signing_record(db, s)
    db.add(Document(org_id=s.org_id, employee_id=s.employee_id, name=f"{'Signed' if d.kind == 'sign' else 'Acknowledged'}: {d.title}"[:120],
                    kind="contract" if d.kind == "sign" else "other", filename=f"signing-record-{str(s.id)[:8]}.pdf",
                    content_type="application/pdf", size=len(record), data=record, shared_with_employee=True,
                    user_name=s.signed_name))
    hr = notify.to_hr(db, s.org_id)
    if d.kind == "sign":
        notify.queue(db, s.org_id, hr, f"Signed: {d.title} by {s.employee.full_name}",
                     f"{s.employee.full_name} signed \"{d.title}\" on {s.signed_at:%d %b %Y %H:%M} UTC.", "sign_done", f"sign-done:{s.id}")
    db.commit()
    return signature_out(s)


class DeclineIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


@router.post("/me/signing/{signature_id}/decline")
def decline(signature_id: uuid.UUID, data: DeclineIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Only documents to sign can be declined (with a reason); a policy is acknowledged."""
    s = my_signature(db, person, signature_id)
    if s.document.kind != "sign":
        raise problem(409, "cannot_decline")
    if s.status != "pending" or s.document.status != "open":
        raise problem(409, "already_signed")
    s.status, s.decline_reason, s.signed_at = "declined", data.reason.strip(), utcnow()
    notify.queue(db, s.org_id, notify.to_hr(db, s.org_id), f"Declined: {s.document.title} by {s.employee.full_name}",
                 f"{s.employee.full_name} declined to sign \"{s.document.title}\".\nReason: {s.decline_reason}",
                 "sign_declined", f"sign-declined:{s.id}")
    db.commit()
    return signature_out(s)


# ---------- the signing record ----------

def signing_record(db: Session, s: Signature) -> bytes:
    d, e = s.document, s.employee
    business = db.get(Business, s.org_id)
    p = pdf.Page()
    p.color(0.075, 0.125, 0.23, stroke=True).rect(36, 36, 523, 770, 1.5)
    p.color(0.075, 0.125, 0.23).text(60, 90, "Signing record" if d.kind == "sign" else "Acknowledgement record", 22, bold=True)
    p.color(0.4, 0.44, 0.52).text(60, 112, business.name, 11)
    rows = [
        ("Document", d.title),
        ("File", f"{d.filename} ({d.size:,} bytes)"),
        ("File fingerprint (SHA-256)", s.sha256 or ""),
        ("Requested by", f"{d.user_name} on {d.sent_on:%d %B %Y}" if d.sent_on else d.user_name),
        ("Person", e.full_name + (f" ({e.code})" if e.code else "")),
        ("Action", "Signed" if d.kind == "sign" else "Read and acknowledged"),
        ("Name typed", s.signed_name or ""),
        ("Date and time (UTC)", f"{s.signed_at:%d %B %Y, %H:%M:%S}" if s.signed_at else ""),
        ("First opened (UTC)", f"{s.viewed_at:%d %B %Y, %H:%M:%S}" if s.viewed_at else ""),
        ("IP address", s.ip or "unknown"),
        ("Browser", s.user_agent or "unknown"),
        ("Record id", str(s.id)),
    ]
    y = 160
    for label, value in rows:
        p.color(0.4, 0.44, 0.52).text(60, y, label, 9, bold=True)
        p.color(0.06, 0.09, 0.16)
        y = p.paragraph(220, y, value, 10, max_width=320, leading=1.35) + 8
    p.color(0.85, 0.87, 0.9, stroke=True).line(60, y + 6, 535, y + 6)
    statement = (f"{e.full_name} confirmed having read the document above and "
                 + ("agreed to sign it" if d.kind == "sign" else "acknowledged it")
                 + " by ticking the confirmation and typing their full name in Nezal HR while signed in to their own "
                   "Nezal account. The fingerprint identifies the exact file: any change to the file gives a different fingerprint.")
    p.color(0.2, 0.25, 0.33)
    p.paragraph(60, y + 30, statement, 10, max_width=475)
    p.color(0.4, 0.44, 0.52).text(60, 790, "Made by Nezal HR. Simple electronic signature with an audit trail.", 8)
    return pdf.build([p], f"{d.title} - {e.full_name}")


@router.get("/signing/signatures/{signature_id}/record.pdf")
def record_pdf(signature_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = db.scalar(select(Signature).where(Signature.id == signature_id, Signature.org_id == person.org_id))
    if s is None or (not person.can_manage and my_signature(db, person, signature_id).id != s.id):
        raise problem(404, "not_found")
    if s.status != "signed":
        raise problem(409, "not_signed")
    return Response(signing_record(db, s), media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="signing-record-{str(s.id)[:8]}.pdf"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


def due_reminders(db: Session, b: Business, now: date) -> int:
    """Daily: 3 days after sending, 2 days before the due date, and weekly once overdue."""
    n = 0
    rows = db.scalars(select(Signature).join(SignDocument).join(Employee, Signature.employee_id == Employee.id).where(
        Signature.org_id == b.id, Signature.status == "pending", SignDocument.status == "open", Employee.status == "active")).all()
    url = notify.link(b.slug, "/my-documents")
    for s in rows:
        d, e = s.document, s.employee
        key = None
        if d.due_date and d.due_date < now:
            week = now.isocalendar()
            key, subject = f"sign-late:{s.id}:{week[0]}-{week[1]}", f"Overdue: {d.title}"
        elif d.due_date and (d.due_date - now).days == 2:
            key, subject = f"sign-due:{s.id}", f"Reminder: {d.title} is due {d.due_date:%d %b %Y}"
        elif s.created_at.date() + timedelta(days=3) <= now:
            key, subject = f"sign-3d:{s.id}", f"Reminder: {d.title}"
        if key:
            n += notify.queue(db, b.id, e.email, subject, f"Hello {e.first_name},\n\n\"{d.title}\" is still waiting for you.\n"
                              f"Open it here: {url}", "sign_reminder", key)
    return n
