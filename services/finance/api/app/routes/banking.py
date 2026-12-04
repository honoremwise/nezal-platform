"""Banking: the bank, mobile money and cash accounts with their balances, bank statements uploaded from the bank's
file (CSV or Excel), and reconciliation: each statement line matched with the books' line for the same money,
or added to the books from here (an expense, money received), or set aside."""

import csv
import hashlib
import io
import uuid
from datetime import date, datetime, timedelta
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Account, BankLine, Journal, JournalLine, TaxRate
from ..service import account_of, audit, balances, by_key, contact_of, natural, post, problem, today
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")
MAX_BYTES = 3 * 1024 * 1024
MATCH_DAYS = 10


def _bank(db: Session, person: Person, account_id: uuid.UUID) -> Account:
    a = db.get(Account, account_id)
    if a is None or a.org_id != person.org_id or a.detail not in ("bank", "cash"):
        raise problem(404, "not_found")
    return a


@router.get("/banking")
def bank_accounts(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Each bank, mobile money and cash account: its balance in the books, what the statement says, and what is left
    to reconcile."""
    accounts = db.scalars(select(Account).where(Account.org_id == person.org_id, Account.detail.in_(("bank", "cash")),
                                                Account.is_active.is_(True)).order_by(Account.code)).all()
    bal = balances(db, person.org_id, until=today(), accounts=[a.id for a in accounts])
    out = []
    for a in accounts:
        lines = db.execute(select(BankLine.status, BankLine.amount).where(BankLine.account_id == a.id)).all()
        out.append({"id": str(a.id), "code": a.code, "name": a.name, "detail": a.detail, "bank_number": a.bank_number,
                    "balance": natural(a, *bal.get(a.id, (0, 0))), "statement": sum(x for s, x in lines if s != "ignored"),
                    "to_review": sum(1 for s, _x in lines if s == "new")})
    return out


def _amount(text: str) -> int:
    t = str(text).replace(" ", "").replace(" ", "").replace(",", "")
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if not t:
        return 0
    n = round(float(t))
    return -n if neg else n


def _day(text: str) -> date:
    t = str(text).strip()[:19]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%d %b %Y", "%d-%b-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise ValueError(t)


def _rows(name: str, data: bytes) -> list[list[str]]:
    if name.lower().endswith((".xlsx", ".xlsm")) or data[:2] == b"PK":
        try:
            from openpyxl import load_workbook

            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
            return [["" if c is None else (c.date().isoformat() if isinstance(c, datetime) else str(c)) for c in row]
                    for row in sheet.iter_rows(values_only=True)]
        except Exception:
            raise problem(422, "unreadable_file") from None
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise problem(422, "unreadable_file")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(io.StringIO(text), dialect)]


HEADS = {"date": ("date", "transactiondate", "valuedate", "postingdate", "bookingdate"),
         "description": ("description", "details", "narrative", "particulars", "memo", "transaction", "remarks"),
         "reference": ("reference", "ref", "transactionid", "chequeno", "id"),
         "amount": ("amount", "value"),
         "money_in": ("credit", "moneyin", "deposit", "deposits", "in", "received"),
         "money_out": ("debit", "moneyout", "withdrawal", "withdrawals", "out", "paid")}


@router.post("/banking/{account_id}/import")
async def import_statement(account_id: uuid.UUID, request: Request, person: Person = Depends(bookkeeper),
                           db: Session = Depends(tenant_db)):
    """The bank's statement file as it is (the body), its name in X-File-Name. The first row names the columns: a date,
    a description, and either an amount (+ in, - out) or money in and money out. Lines already imported are skipped."""
    a = _bank(db, person, account_id)
    data = await request.body()
    if len(data) > MAX_BYTES:
        raise problem(413, "file_too_big")
    added, skipped, bad = add_rows(db, a, _rows(unquote(request.headers.get("x-file-name") or ""), data))
    auto = auto_match(db, a)
    audit(db, person.org_id, person.email, who(person), "statement.imported", a.name, added=added, matched=auto, skipped=skipped)
    db.commit()
    return {"added": added, "skipped": skipped, "unreadable_rows": bad[:50], "matched": auto}


def add_line(db: Session, a: Account, day: date, amount: int, text: str, ref: str | None) -> bool:
    """One statement line (+ in, - out), kept once however often it arrives. True when it is new."""
    text = (text or ref or "—")[:300]
    ref = (ref or "")[:80] or None
    fingerprint = hashlib.sha256(f"{day}|{amount}|{text}|{ref}".encode()).hexdigest()
    if db.scalar(select(BankLine.id).where(BankLine.account_id == a.id, BankLine.fingerprint == fingerprint)):
        return False
    db.add(BankLine(org_id=a.org_id, account_id=a.id, date=day, description=text, reference=ref, amount=amount,
                    fingerprint=fingerprint, status="new"))
    db.flush()
    return True


def add_rows(db: Session, a: Account, rows: list[list[str]]) -> tuple[int, int, list[int]]:
    """A statement's rows (the first names the columns: a date, a description, and an amount (+ in, - out) or money in
    and money out): (added, already there, unreadable row numbers)."""
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if len(rows) < 2:
        raise problem(422, "empty_file")
    heads = ["".join(ch for ch in str(h).lower() if ch.isalnum()) for h in rows[0]]
    at = {k: next((i for i, h in enumerate(heads) if h in names), None) for k, names in HEADS.items()}
    if at["date"] is None or (at["amount"] is None and at["money_in"] is None and at["money_out"] is None):
        raise problem(422, "columns_missing")
    added, skipped, bad = 0, 0, []
    for n, row in enumerate(rows[1:], start=2):
        cell = lambda k: str(row[at[k]]).strip() if at[k] is not None and at[k] < len(row) else ""  # noqa: E731
        try:
            day = _day(cell("date"))
            amount = _amount(cell("amount")) if at["amount"] is not None else _amount(cell("money_in") or "0") - abs(_amount(cell("money_out") or "0"))
        except (ValueError, TypeError):
            bad.append(n)
            continue
        if not amount:
            continue
        if add_line(db, a, day, amount, cell("description") or cell("reference"), cell("reference")):
            added += 1
        else:
            skipped += 1
    return added, skipped, bad


def candidates(db: Session, line: BankLine) -> list[JournalLine]:
    """The books' lines on this account for the same money, near the date, not reconciled yet: the closest first."""
    q = (select(JournalLine).join(Journal, Journal.id == JournalLine.journal_id)
         .where(JournalLine.account_id == line.account_id, JournalLine.reconciled.is_(False),
                Journal.date >= line.date - timedelta(days=MATCH_DAYS), Journal.date <= line.date + timedelta(days=MATCH_DAYS)))
    q = q.where(JournalLine.debit == line.amount) if line.amount > 0 else q.where(JournalLine.credit == -line.amount)
    found = db.scalars(q).all()
    return sorted(found, key=lambda x: abs((db.get(Journal, x.journal_id).date - line.date).days))


def auto_match(db: Session, a: Account) -> int:
    """New statement lines with exactly one possible match in the books are matched."""
    n = 0
    for line in db.scalars(select(BankLine).where(BankLine.account_id == a.id, BankLine.status == "new")):
        found = candidates(db, line)
        if len(found) == 1:
            _match(line, found[0])
            n += 1
    return n


def _match(line: BankLine, jl: JournalLine) -> None:
    line.status, line.journal_line_id = "matched", jl.id
    jl.reconciled = True


def line_out(db: Session, line: BankLine, suggest: bool = False) -> dict:
    out = {"id": str(line.id), "date": line.date.isoformat(), "description": line.description, "reference": line.reference,
           "amount": line.amount, "status": line.status}
    if line.journal_line_id:
        jl = db.get(JournalLine, line.journal_line_id)
        j = db.get(Journal, jl.journal_id) if jl else None
        out["matched"] = {"journal_id": str(j.id), "number": j.number, "date": j.date.isoformat(), "memo": j.memo} if j else None
    if suggest and line.status == "new":
        out["suggestions"] = [{"journal_line_id": str(x.id), "journal_id": str(x.journal_id), "date": db.get(Journal, x.journal_id).date.isoformat(),
                               "memo": db.get(Journal, x.journal_id).memo} for x in candidates(db, line)[:3]]
    return out


@router.get("/banking/{account_id}/lines")
def statement(account_id: uuid.UUID, status: Literal["new", "matched", "ignored", "all"] = "new",
              person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    a = _bank(db, person, account_id)
    q = select(BankLine).where(BankLine.account_id == a.id)
    if status != "all":
        q = q.where(BankLine.status == status)
    return [line_out(db, x, suggest=True) for x in db.scalars(q.order_by(BankLine.date.desc()).limit(500))]


def _line(db: Session, person: Person, line_id: uuid.UUID) -> BankLine:
    x = db.get(BankLine, line_id)
    if x is None or x.org_id != person.org_id:
        raise problem(404, "not_found")
    return x


class MatchIn(BaseModel):
    journal_line_id: uuid.UUID


@router.post("/bank-lines/{line_id}/match")
def match(line_id: uuid.UUID, data: MatchIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    x = _line(db, person, line_id)
    jl = db.get(JournalLine, data.journal_line_id)
    if x.status != "new" or jl is None or jl.org_id != person.org_id or jl.account_id != x.account_id or jl.reconciled:
        raise problem(409, "cannot_match")
    if (jl.debit - jl.credit) != x.amount:
        raise problem(422, "amounts_differ")
    _match(x, jl)
    db.commit()
    return line_out(db, x)


class CreateIn(BaseModel):
    account_id: uuid.UUID  # the other side: an expense (money out), income (money in), or any account
    description: str | None = Field(default=None, max_length=300)
    contact_id: uuid.UUID | None = None
    tax_rate_id: uuid.UUID | None = None  # the amount includes this VAT


@router.post("/bank-lines/{line_id}/create")
def create_from_line(line_id: uuid.UUID, data: CreateIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A statement line not in the books yet (bank charges, money received...): posted from here and matched."""
    x = _line(db, person, line_id)
    if x.status != "new":
        raise problem(409, "cannot_match")
    bank = db.get(Account, x.account_id)
    other = account_of(db, person.org_id, data.account_id, "account_id")
    if other.detail in ("receivable", "payable"):
        raise problem(422, "use_documents", "account_id")
    contact = contact_of(db, person.org_id, data.contact_id, "contact_id").id if data.contact_id else None
    gross = abs(x.amount)
    rate = db.get(TaxRate, data.tax_rate_id) if data.tax_rate_id else None
    net = round(gross * 10000 / (10000 + rate.rate)) if rate and rate.rate else gross
    vat = gross - net if rate else 0
    text = (data.description or x.description).strip()[:300]
    if x.amount > 0:
        lines = [{"account": bank, "debit": gross}, {"account": other, "credit": net, "description": text}]
        if vat:
            lines.append({"account": by_key(db, person.org_id, "vat_out"), "credit": vat, "description": "VAT"})
    else:
        lines = [{"account": other, "debit": net, "description": text}, {"account": bank, "credit": gross}]
        if vat:
            lines.insert(1, {"account": by_key(db, person.org_id, "vat_in"), "debit": vat, "description": "VAT"})
    j = post(db, person.org_id, x.date, text, lines, who(person), "expense" if x.amount < 0 else "manual", contact_id=contact)
    _match(x, next(line for line in j.lines if line.account_id == bank.id))
    audit(db, person.org_id, person.email, who(person), "bank_line.posted", text, amount=x.amount)
    db.commit()
    return line_out(db, x)


@router.post("/bank-lines/{line_id}/ignore")
def ignore(line_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    x = _line(db, person, line_id)
    if x.status != "new":
        raise problem(409, "cannot_match")
    x.status = "ignored"
    db.commit()
    return line_out(db, x)


@router.post("/bank-lines/{line_id}/undo")
def undo(line_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Back to be reviewed: a match undone (the books' line is no longer reconciled), or a line set aside brought back."""
    x = _line(db, person, line_id)
    if x.journal_line_id:
        jl = db.get(JournalLine, x.journal_line_id)
        if jl:
            jl.reconciled = False
    x.status, x.journal_line_id = "new", None
    db.commit()
    return line_out(db, x, suggest=True)

