"""Paying approved payment requests.

Finance (the agents of the desks the requests are on, and administrators) sees the payment requests to pay, waiting
for approval and paid; downloads the selected ones as one bank / mobile money file; and records each payment made
(date, how, reference, a proof), which tells the requester and solves the request. Everything is in the audit history.
"""

import csv
import io
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import files as filestore
from .. import richtext, service
from ..auth import Person, current_person
from ..models import AuditEntry, Supplier, Ticket, utcnow
from ..service import answer, audit, is_paid, payee_detail, total_of
from .api import my_desks, problem, tenant_db, who
from .tickets import _agent_ticket, detail

router = APIRouter(prefix="/api")
STATES = {"to_pay": ("new", "open", "waiting"), "waiting": ("approval", "changes")}


def _payee(db: Session, t: Ticket) -> tuple[Supplier | None, dict | None]:
    a = answer(t, "supplier")
    if a and a.get("ref"):
        try:
            return db.get(Supplier, uuid.UUID(a["ref"])), a
        except ValueError:
            pass
    return None, a


def payment_row(db: Session, t: Ticket) -> dict:
    supplier, payee = _payee(db, t)
    account = answer(t, "account")
    items = answer(t, "items")
    dest = next((a["value"] for a in t.answers or [] if a["key"] == "destination"), None)
    return {"id": str(t.id), "number": t.number, "subject": t.subject, "status": t.status, "desk": t.desk.name,
            "requester_name": t.requester_name, "created_at": t.created_at.isoformat(),
            "payee": payee["value"] if payee else None, "payee_id": payee.get("ref") if payee else None,
            # Paid to the details confirmed now (a change waiting for a second person is not used).
            "pay_to": (payee_detail(supplier) if supplier else None) or dest or (payee or {}).get("detail"),
            "destination": dest, "account": account["value"] if account else None, "account_id": account.get("ref") if account else None,
            "total": total_of(t) or 0, "currency": (items or {}).get("currency", "RWF"),
            "duplicates": (t.payment or {}).get("duplicates", []), "paid": (t.payment or {}).get("paid")}


def _mine(db: Session, person: Person):
    desks = my_desks(db, person)
    if not desks:
        raise problem(403, "agents_only")
    return select(Ticket).where(Ticket.org_id == person.org_id, Ticket.desk_id.in_(list(desks)),
                                Ticket.answers.contains([{"kind": "items"}]))


@router.get("/payments")
def payments(state: Literal["to_pay", "waiting", "paid"] = "to_pay", person: Person = Depends(current_person),
             db: Session = Depends(tenant_db)):
    """Payment requests: approved and still to pay, waiting for approval, or paid (the last 300)."""
    rows = db.scalars(_mine(db, person).order_by(Ticket.created_at.desc()).limit(2000)).all()
    if state == "paid":
        found = sorted((t for t in rows if is_paid(t)), key=lambda t: t.payment["paid"]["at"], reverse=True)[:300]
    else:
        found = [t for t in rows if t.status in STATES[state] and not is_paid(t)]
    counts = {"to_pay": sum(1 for t in rows if t.status in STATES["to_pay"] and not is_paid(t)),
              "waiting": sum(1 for t in rows if t.status in STATES["waiting"]),
              "paid": sum(1 for t in rows if is_paid(t))}
    out = [payment_row(db, t) for t in found]
    return {"payments": out, "counts": counts, "total": sum(r["total"] for r in out)}


class PaidIn(BaseModel):
    paid_on: date
    method: Literal["bank", "momo", "cash", "cheque"]
    reference: str = Field(min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=500)
    attachments: list[dict] = Field(default_factory=list, max_length=filestore.MAX_PER_SEND)  # the proof: [{"id", "claim"}]


METHODS = {"bank": "bank transfer", "momo": "mobile money", "cash": "cash", "cheque": "cheque"}


@router.post("/tickets/{ticket_id}/paid")
def mark_paid(ticket_id: uuid.UUID, data: PaidIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The payment was made: the requester is told (with the proof), and the request is solved."""
    t = _agent_ticket(db, person, ticket_id)
    if total_of(t) is None:
        raise problem(409, "not_a_payment")
    if is_paid(t):
        raise problem(409, "already_paid")
    if t.status not in STATES["to_pay"]:
        raise problem(409, "waiting_for_approval" if t.status in STATES["waiting"] else "not_to_pay")
    if data.paid_on > date.today():
        raise problem(422, "paid_in_future", "paid_on")
    me = person.email.lower()
    proof = filestore.claimable(db, data.attachments, me) if data.attachments else {}
    reference = data.reference.strip()
    t.payment = {**(t.payment or {}), "paid": {"on": data.paid_on.isoformat(), "method": data.method, "reference": reference,
                                                "by": who(person), "by_email": me, "at": utcnow().isoformat()}}
    row = payment_row(db, t)
    text = (f"Paid on {data.paid_on:%d %b %Y} by {METHODS[data.method]}: {row['total']:,} {row['currency']}"
            f"{' to ' + row['pay_to'] if row['pay_to'] else ''}. Reference: {reference}."
            + (f"\n{data.note.strip()}" if data.note and data.note.strip() else ""))
    service.reply(db, t, author_kind="agent", name=who(person), email=me, body=richtext.from_text(text), files=proof, fmt="html")
    service.set_status(db, t, "resolved", who(person))
    from ..events import record

    items = answer(t, "items")
    record(db, "desk.payment.paid", t.org_id, ticket_id=t.id, number=t.number, subject=t.subject, payee=row["payee"],
           pay_to=row["pay_to"], account=row["account"], fund_id=row["account_id"], total=row["total"], currency=row["currency"], paid_on=data.paid_on,
           method=data.method, reference=reference, kind=next((a["value"] for a in t.answers if a["key"] == "payment_kind"), None),
           lines=(items or {}).get("value", {}).get("lines", []))  # for Nezal Finance: the expense, out of that account
    audit(db, person.org_id, me, who(person), "payment.paid", f"#{t.number} {t.subject}", amount=row["total"],
          currency=row["currency"], payee=row["payee"], pay_to=row["pay_to"], reference=reference, method=data.method)
    db.commit()
    service.to_calendar(db, t)
    return detail(t, True, person)


@router.get("/payments/batch.csv")
def batch_file(ids: str = Query(min_length=1, max_length=20000), person: Person = Depends(current_person),
               db: Session = Depends(tenant_db)):
    """The selected payments as one file for the bank or mobile money upload: who, where, how much, what for."""
    try:
        wanted = [uuid.UUID(x) for x in ids.split(",") if x.strip()][:500]
    except ValueError:
        raise problem(422, "invalid", "ids") from None
    rows = db.scalars(_mine(db, person).where(Ticket.id.in_(wanted)).order_by(Ticket.number)).all()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Reference", "Beneficiary", "Bank", "Account number", "MoMo number", "Amount", "Currency", "Motif", "Source of funds"])
    for t in rows:
        supplier, _ = _payee(db, t)
        r = payment_row(db, t)
        motif = next((a for a in t.answers if a["key"] == "motif"), None)
        reason = (richtext.plain(motif["value"]) if motif and motif.get("format") == "html" else (motif or {}).get("value")) or t.subject
        w.writerow([f"#{t.number}", r["payee"] or "", (supplier.bank_name if supplier else "") or "",
                    (supplier.account_number if supplier else "") or ("" if supplier else r["destination"] or ""),
                    (supplier.momo_number if supplier else "") or "", r["total"], r["currency"], " ".join(str(reason).split())[:140],
                    r["account"] or ""])
    audit(db, person.org_id, person.email, who(person), "payment.batch_downloaded", f"{len(rows)} payments",
          numbers=[t.number for t in rows], total=sum(total_of(t) or 0 for t in rows))
    db.commit()
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="payments-{date.today().isoformat()}.csv"'})


@router.get("/audit")
def audit_history(limit: int = Query(100, ge=1, le=500), person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Who changed what, when (administrators and finance)."""
    if not person.can_manage and not my_desks(db, person):
        raise problem(403, "agents_only")
    rows = db.scalars(select(AuditEntry).where(AuditEntry.org_id == person.org_id).order_by(AuditEntry.at.desc()).limit(limit))
    return [{"at": e.at.isoformat(), "who": e.who_name, "email": e.who_email, "action": e.action, "target": e.target,
             "detail": e.detail} for e in rows]
