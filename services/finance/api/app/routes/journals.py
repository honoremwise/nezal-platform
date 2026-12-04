"""Journal entries (manual ones, and every posting of the documents), expenses paid at once, transfers between bank
accounts, opening balances, and the general ledger of an account."""

import uuid
from datetime import date
from datetime import date as Day  # for fields beside one named "date"

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Account, Journal, JournalLine, TaxRate
from ..service import (
    account_of,
    audit,
    balances,
    by_key,
    clean,
    contact_of,
    money_account,
    natural,
    post,
    problem,
    reverse,
    tax_on,
    today,
)
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


def journal_out(j: Journal) -> dict:
    return {"id": str(j.id), "number": j.number, "date": j.date.isoformat(), "memo": j.memo, "source": j.source,
            "source_id": str(j.source_id) if j.source_id else None, "created_by": j.created_by,
            "reversed": j.reversed_by is not None, "total": sum(x.debit for x in j.lines),
            "lines": [{"account_id": str(x.account_id), "account": f"{x.account.code} {x.account.name}", "debit": x.debit,
                       "credit": x.credit, "description": x.description} for x in j.lines]}


@router.get("/journals")
def journals(source: str = "all", since: date | None = None, until: date | None = None, limit: int = Query(200, ge=1, le=1000),
             person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    q = select(Journal).where(Journal.org_id == person.org_id)
    if source != "all":
        q = q.where(Journal.source == source)
    if since:
        q = q.where(Journal.date >= since)
    if until:
        q = q.where(Journal.date <= until)
    return [journal_out(j) for j in db.scalars(q.order_by(Journal.date.desc(), Journal.number.desc()).limit(limit))]


class JLineIn(BaseModel):
    account_id: uuid.UUID
    debit: int = Field(default=0, ge=0, le=10**14)
    credit: int = Field(default=0, ge=0, le=10**14)
    description: str | None = Field(default=None, max_length=300)
    contact_id: uuid.UUID | None = None


class JournalIn(BaseModel):
    date: date
    memo: str = Field(min_length=1, max_length=300)
    lines: list[JLineIn] = Field(min_length=2, max_length=200)
    opening: bool = False  # opening balances (when starting the books in Nezal)
    # An accrual (or a prepayment): reversed by itself on this day, usually the first of next month.
    reverse_on: Day | None = None


@router.post("/journals", status_code=201)
def add_journal(data: JournalIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A manual journal: debits must equal credits. Receivables and payables are moved through invoices and bills."""
    lines = []
    for i, x in enumerate(data.lines):
        a = account_of(db, person.org_id, x.account_id, f"lines.{i}.account_id")
        if x.debit and x.credit:
            raise problem(422, "one_side", f"lines.{i}")
        if a.detail in ("receivable", "payable") and not data.opening:
            raise problem(422, "use_documents", f"lines.{i}.account_id")
        contact = contact_of(db, person.org_id, x.contact_id, f"lines.{i}.contact_id").id if x.contact_id else None
        lines.append({"account": a, "debit": x.debit, "credit": x.credit, "description": clean(x.description), "contact_id": contact})
    j = post(db, person.org_id, data.date, data.memo.strip(), lines, who(person), "opening" if data.opening else "manual")
    if data.reverse_on:
        if data.reverse_on <= data.date:
            raise problem(422, "reverse_after_date", "reverse_on")
        reverse(db, j, data.reverse_on, who(person), f"Reversal of accrual: {j.memo}"[:300])
    audit(db, person.org_id, person.email, who(person), "journal.added", f"Journal {j.number} · {j.memo}", total=sum(x.debit for x in j.lines),
          ref=f"/api/journals/{j.id}", id=str(j.id), **({"reverse_on": data.reverse_on.isoformat()} if data.reverse_on else {}))
    db.commit()
    return journal_out(j)


@router.get("/journals/{journal_id}")
def journal(journal_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    j = db.get(Journal, journal_id)
    if j is None or j.org_id != person.org_id:
        raise problem(404, "not_found")
    return journal_out(j)


class ReverseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/journals/{journal_id}/reverse")
def reverse_journal(journal_id: uuid.UUID, data: ReverseIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A manual journal, expense or transfer undone (documents are voided instead, which also changes what is owed)."""
    j = db.get(Journal, journal_id)
    if j is None or j.org_id != person.org_id:
        raise problem(404, "not_found")
    if j.source not in ("manual", "opening", "expense"):
        raise problem(409, "void_the_document")
    back = reverse(db, j, today(), who(person), f"Reversed: {j.memo} ({data.reason})")
    audit(db, person.org_id, person.email, who(person), "journal.reversed", f"Journal {j.number} · {j.memo}", reason=data.reason)
    db.commit()
    return journal_out(back)


# ---------- expenses and transfers ----------

class ExpenseLineIn(BaseModel):
    account_id: uuid.UUID
    description: str = Field(min_length=1, max_length=300)
    amount: int = Field(gt=0, le=10**13)  # without VAT
    tax_rate_id: uuid.UUID | None = None


class ExpenseIn(BaseModel):
    date: date
    paid_from: uuid.UUID  # bank, mobile money or cash account
    contact_id: uuid.UUID | None = None  # who was paid
    payee: str | None = Field(default=None, max_length=160)  # or a name, for a one-off
    reference: str | None = Field(default=None, max_length=80)
    lines: list[ExpenseLineIn] = Field(min_length=1, max_length=50)


@router.post("/expenses", status_code=201)
def add_expense(data: ExpenseIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Money spent and paid at once (no bill): each line's account, input VAT, out of the bank or cash."""
    bank = money_account(db, person.org_id, data.paid_from, "paid_from")
    contact = contact_of(db, person.org_id, data.contact_id, "contact_id") if data.contact_id else None
    lines, vat = [], 0
    for i, x in enumerate(data.lines):
        a = account_of(db, person.org_id, x.account_id, f"lines.{i}.account_id", types=("expense", "asset"))
        rate = db.get(TaxRate, x.tax_rate_id) if x.tax_rate_id else None
        if x.tax_rate_id and (rate is None or rate.org_id != person.org_id):
            raise problem(422, "invalid", f"lines.{i}.tax_rate_id")
        vat += tax_on(x.amount, rate)
        lines.append({"account": a, "debit": x.amount, "description": x.description.strip()})
    if vat:
        lines.append({"account": by_key(db, person.org_id, "vat_in"), "debit": vat, "description": "VAT"})
    total = sum(x["debit"] for x in lines)
    from .approvals import check_and_record, waiting_response

    if not check_and_record(db, person, "expense", None, total, f"Expense: {data.lines[0].description.strip()} ({total:,})",
                            {"data": data.model_dump(mode="json")}):
        from ..models import Approval

        a = db.scalar(select(Approval).where(Approval.org_id == person.org_id, Approval.kind == "expense")
                      .order_by(Approval.created_at.desc()).limit(1))
        db.commit()
        return waiting_response(a, person)
    lines.append({"account": bank, "credit": total})
    payee = contact.name if contact else clean(data.payee)
    memo = "Expense" + (f" · {payee}" if payee else "") + (f" ({clean(data.reference)})" if clean(data.reference) else "") \
        + f": {data.lines[0].description.strip()}" + (" …" if len(data.lines) > 1 else "")
    j = post(db, person.org_id, data.date, memo, lines, who(person), "expense", contact_id=contact.id if contact else None)
    audit(db, person.org_id, person.email, who(person), "expense.added", memo, total=total)
    db.commit()
    return journal_out(j)


class TransferIn(BaseModel):
    date: date
    from_account: uuid.UUID
    to_account: uuid.UUID
    amount: int = Field(gt=0, le=10**14)
    memo: str | None = Field(default=None, max_length=300)


@router.post("/transfers", status_code=201)
def transfer(data: TransferIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Money moved between two of the business's bank, mobile money or cash accounts."""
    a = money_account(db, person.org_id, data.from_account, "from_account")
    b = money_account(db, person.org_id, data.to_account, "to_account")
    if a.id == b.id:
        raise problem(422, "same_account", "to_account")
    j = post(db, person.org_id, data.date, clean(data.memo) or f"Transfer {a.name} → {b.name}",
             [{"account": b, "debit": data.amount}, {"account": a, "credit": data.amount}], who(person), "manual")
    audit(db, person.org_id, person.email, who(person), "transfer.added", j.memo, amount=data.amount)
    db.commit()
    return journal_out(j)


# ---------- the general ledger ----------

@router.get("/ledger/{account_id}")
def ledger(account_id: uuid.UUID, since: date | None = None, until: date | None = None,
           person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """An account's lines in a period, oldest first, with the balance after each (from the balance before it)."""
    a = db.get(Account, account_id)
    if a is None or a.org_id != person.org_id:
        raise problem(404, "not_found")
    until = until or today()
    since = since or date(until.year, 1, 1)
    from datetime import timedelta

    before = balances(db, person.org_id, until=since - timedelta(days=1), accounts=[a.id]).get(a.id, (0, 0))
    running = natural(a, *before)
    opening = running
    rows = db.execute(select(JournalLine, Journal).join(Journal, Journal.id == JournalLine.journal_id)
                      .where(JournalLine.account_id == a.id, Journal.date >= since, Journal.date <= until)
                      .order_by(Journal.date, Journal.number, JournalLine.position)).all()
    out = []
    for line, j in rows:
        running += natural(a, line.debit, line.credit)
        out.append({"journal_id": str(j.id), "number": j.number, "date": j.date.isoformat(), "memo": j.memo, "source": j.source,
                    "source_id": str(j.source_id) if j.source_id else None, "description": line.description,
                    "debit": line.debit, "credit": line.credit, "balance": running, "reconciled": line.reconciled})
    return {"account": {"id": str(a.id), "code": a.code, "name": a.name, "type": a.type, "detail": a.detail},
            "since": since.isoformat(), "until": until.isoformat(), "opening": opening, "closing": running, "lines": out}

