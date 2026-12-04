"""The rules of the books: the starter chart of accounts, posting documents to journals, balances, and checks.

Every posting is a journal whose lines balance (debits = credits). Documents are posted when approved:
    invoice      DR receivable (total)        CR each line's income account, CR VAT payable (output VAT)
    bill         DR each line's account, DR VAT receivable (input VAT)        CR payable (total)
    payment in   DR the bank or cash account  CR receivable
    payment out  DR payable                   CR the bank or cash account
    expense      DR each line's account (+ input VAT)                       CR the bank or cash account
Voiding reverses the journal with a new one (nothing posted is ever changed or deleted), so the history stays whole.
"""

import re
import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (
    DETAILS,
    Account,
    AuditEntry,
    Bill,
    Business,
    Contact,
    Invoice,
    Journal,
    JournalLine,
    TaxRate,
    utcnow,
)

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_AMOUNT = 10**14


def problem(status: int, code: str, field: str | None = None, **more) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {}), **more})


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def audit(db: Session, org_id: uuid.UUID, email: str, name: str, action: str, target: str, **detail) -> None:
    from . import webhooks

    webhooks.from_audit(db, org_id, action, target, {**detail, "by": name or email})
    detail.pop("ref", None)
    db.add(AuditEntry(org_id=org_id, who_email=(email or "").lower()[:254], who_name=(name or email or "Nezal")[:120],
                      action=action[:60], target=target[:200], detail=detail))


# ---------- the starter books ----------

# code, name, type, detail, key
CHART = [
    ("1000", "Main bank account", "asset", "bank", "bank"),
    ("1010", "Mobile money", "asset", "bank", "momo"),
    ("1050", "Cash", "asset", "cash", "cash"),
    ("1100", "Accounts receivable", "asset", "receivable", "receivable"),
    ("1200", "VAT receivable (input VAT)", "asset", "vat_in", "vat_in"),
    ("1300", "Stock", "asset", "current_asset", "stock"),
    ("1400", "Prepayments", "asset", "current_asset", None),
    ("1500", "Equipment and furniture", "asset", "fixed_asset", None),
    ("1510", "Vehicles", "asset", "fixed_asset", None),
    ("1590", "Accumulated depreciation", "asset", "fixed_asset", None),
    ("2000", "Accounts payable", "liability", "payable", "payable"),
    ("2100", "VAT payable (output VAT)", "liability", "vat_out", "vat_out"),
    ("2200", "PAYE payable", "liability", "payroll", "paye"),
    ("2210", "RSSB payable", "liability", "payroll", "rssb"),
    ("2220", "Net pay payable", "liability", "payroll", "net_pay"),
    ("2300", "Other current liabilities", "liability", "current_liability", None),
    ("2500", "Loans", "liability", "long_term_liability", None),
    ("3000", "Owner's capital", "equity", "equity", "capital"),
    ("3100", "Opening balances", "equity", "equity", "opening"),
    ("3900", "Retained earnings", "equity", "retained", "retained"),
    ("4000", "Sales", "income", "income", "sales"),
    ("4100", "Services", "income", "income", "services"),
    ("4900", "Other income", "income", "other_income", None),
    ("5000", "Cost of goods sold", "expense", "cost_of_sales", "cogs"),
    ("6000", "Salaries and wages", "expense", "expense", "salaries"),
    ("6010", "Employer social security (RSSB)", "expense", "expense", "employer_rssb"),
    ("6100", "Rent", "expense", "expense", None),
    ("6200", "Electricity and water", "expense", "expense", None),
    ("6300", "Internet and phone", "expense", "expense", None),
    ("6400", "Office supplies", "expense", "expense", "office"),
    ("6500", "Transport and travel", "expense", "expense", "travel"),
    ("6600", "Repairs and maintenance", "expense", "expense", None),
    ("6700", "Professional fees", "expense", "expense", None),
    ("6800", "Bank charges", "expense", "expense", "bank_charges"),
    ("6900", "Other expenses", "expense", "expense", "other_expense"),
    ("7000", "Depreciation", "expense", "other_expense", None),
]
TAXES = [("VAT 18%", 1800), ("Zero-rated 0%", 0), ("Exempt", 0)]


def starter(db: Session, org_id: uuid.UUID) -> None:
    """A new business starts with a chart of accounts for a Rwandan small business and the VAT rates."""
    if db.scalar(select(Account.id).where(Account.org_id == org_id).limit(1)):
        return
    for code, name, kind, detail, key in CHART:
        db.add(Account(org_id=org_id, code=code, name=name, type=kind, detail=detail, key=key, is_active=True))
    for name, rate in TAXES:
        db.add(TaxRate(org_id=org_id, name=name, rate=rate, is_active=True))
    db.flush()


def by_key(db: Session, org_id: uuid.UUID, key: str) -> Account:
    a = db.scalar(select(Account).where(Account.org_id == org_id, Account.key == key))
    if a is None:
        raise problem(409, "account_missing", key=key)
    return a


def account_of(db: Session, org_id: uuid.UUID, account_id, where: str, types: tuple[str, ...] | None = None,
               details: tuple[str, ...] | None = None) -> Account:
    try:
        a = db.get(Account, uuid.UUID(str(account_id)))
    except (ValueError, TypeError):
        a = None
    if a is None or a.org_id != org_id or not a.is_active:
        raise problem(422, "invalid_account", where)
    if (types and a.type not in types) or (details and a.detail not in details):
        raise problem(422, "invalid_account", where)
    return a


def money_account(db: Session, org_id: uuid.UUID, account_id, where: str) -> Account:
    """A bank, mobile money or cash account (where money comes in and goes out)."""
    return account_of(db, org_id, account_id, where, details=("bank", "cash"))


def contact_of(db: Session, org_id: uuid.UUID, contact_id, where: str, kind: str | None = None) -> Contact:
    try:
        c = db.get(Contact, uuid.UUID(str(contact_id)))
    except (ValueError, TypeError):
        c = None
    if c is None or c.org_id != org_id:
        raise problem(422, "invalid_contact", where)
    if kind and c.kind not in (kind, "both"):
        raise problem(422, "invalid_contact", where)
    return c


# ---------- journals ----------

def open_period(db: Session, org_id: uuid.UUID, day: date, where: str = "date") -> None:
    """Nothing is added or changed on or before the date the books are closed until."""
    b = db.get(Business, org_id)
    if b and b.closed_until and day <= b.closed_until:
        raise problem(409, "period_closed", where, until=b.closed_until.isoformat())


def post(db: Session, org_id: uuid.UUID, day: date, memo: str, lines: list[dict], who: str, source: str = "manual",
         source_id: uuid.UUID | None = None, contact_id: uuid.UUID | None = None, external_key: str | None = None) -> Journal:
    """A balanced journal. lines: [{"account": Account, "debit": n} or {"account", "credit": n}, "description", "contact_id"}].
    Lines of zero are left out; debits must equal credits."""
    open_period(db, org_id, day)
    kept = [x for x in lines if int(x.get("debit") or 0) or int(x.get("credit") or 0)]
    debit = sum(int(x.get("debit") or 0) for x in kept)
    credit = sum(int(x.get("credit") or 0) for x in kept)
    if not kept or debit != credit:
        raise problem(422, "not_balanced", debit=debit, credit=credit)
    if any(int(x.get("debit") or 0) < 0 or int(x.get("credit") or 0) < 0 for x in kept):
        raise problem(422, "negative_amount")
    b = db.scalar(select(Business).where(Business.id == org_id).with_for_update())
    b.journal_seq += 1
    j = Journal(org_id=org_id, number=b.journal_seq, date=day, memo=memo[:300], source=source, source_id=source_id,
                contact_id=contact_id, external_key=external_key, created_by=who[:120])
    for i, x in enumerate(kept):
        j.lines.append(JournalLine(org_id=org_id, position=i, account_id=x["account"].id, debit=int(x.get("debit") or 0),
                                   credit=int(x.get("credit") or 0), description=(x.get("description") or None) and x["description"][:300],
                                   contact_id=x.get("contact_id") or contact_id, reconciled=False))
    db.add(j)
    db.flush()
    return j


def reverse(db: Session, j: Journal, day: date, who: str, memo: str | None = None) -> Journal:
    """The journal undone by its mirror (debits become credits), dated the day it is voided."""
    if j.reversed_by is not None:
        raise problem(409, "already_reversed")
    back = post(db, j.org_id, day, memo or f"Void: {j.memo}", [
        {"account": x.account, "debit": x.credit, "credit": x.debit, "description": x.description, "contact_id": x.contact_id}
        for x in j.lines], who, "void", j.source_id, j.contact_id)
    j.reversed_by = back.id
    return back


# ---------- documents (invoices and bills) ----------

def tax_on(amount: int, rate: TaxRate | None) -> int:
    if rate is None or not rate.rate:
        return 0
    return int((Decimal(amount) * Decimal(rate.rate) / Decimal(10000)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def line_amount(quantity: Decimal, unit_price: int) -> int:
    return int((quantity * Decimal(unit_price)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def due_after(day: date, terms_days: int) -> date:
    return day + timedelta(days=max(0, terms_days))


def totals(doc: Invoice | Bill) -> None:
    doc.subtotal = sum(x.amount for x in doc.lines)
    doc.tax = sum(x.tax for x in doc.lines)
    doc.total = doc.subtotal + doc.tax


def post_invoice(db: Session, inv: Invoice, who: str, extra: list[dict] | None = None) -> Journal:
    """extra: more lines in the same journal (the cost of the stock sold), reversed with it when the invoice is voided."""
    from .currency import conv

    rate = inv.rate or 1  # another currency: each amount at the invoice's rate; the receivable is what they add up to
    lines = []
    for x in inv.lines:
        lines.append({"account": db.get(Account, x.account_id), "credit": conv(x.amount, rate), "description": x.description})
    if inv.tax:
        lines.append({"account": by_key(db, inv.org_id, "vat_out"), "credit": conv(inv.tax, rate), "description": f"VAT, invoice {inv.number}"})
    inv.base_total = sum(x["credit"] for x in lines)
    lines.insert(0, {"account": by_key(db, inv.org_id, "receivable"), "debit": inv.base_total, "description": f"Invoice {inv.number}"})
    lines += extra or []
    j = post(db, inv.org_id, inv.date, f"Invoice {inv.number} · {inv.contact.name}", lines, who, "invoice", inv.id, inv.contact_id)
    inv.journal_id = j.id
    return j


def post_bill(db: Session, bill: Bill, who: str, extra: list[dict] | None = None) -> Journal:
    from .currency import conv

    rate = bill.rate or 1
    lines = [{"account": db.get(Account, x.account_id), "debit": conv(x.amount, rate), "description": x.description} for x in bill.lines]
    if bill.tax:
        lines.append({"account": by_key(db, bill.org_id, "vat_in"), "debit": conv(bill.tax, rate), "description": f"VAT, bill {bill.number}"})
    bill.base_total = sum(x["debit"] for x in lines)
    lines += extra or []
    lines.append({"account": by_key(db, bill.org_id, "payable"), "credit": bill.base_total, "description": f"Bill {bill.number}"})
    j = post(db, bill.org_id, bill.date, f"Bill {bill.number} · {bill.contact.name}" + (f" ({bill.reference})" if bill.reference else ""),
             lines, who, "bill", bill.id, bill.contact_id)
    bill.journal_id = j.id
    return j


def settle(doc: Invoice | Bill) -> None:
    """Open until paid in full; paid once it is."""
    if doc.status in ("open", "paid"):
        doc.status = "paid" if doc.paid >= doc.total else "open"


# ---------- balances ----------

def balances(db: Session, org_id: uuid.UUID, until: date | None = None, since: date | None = None,
             accounts: list[uuid.UUID] | None = None) -> dict[uuid.UUID, tuple[int, int]]:
    """Debits and credits per account, of the journals dated in [since, until]."""
    q = (select(JournalLine.account_id, func.coalesce(func.sum(JournalLine.debit), 0), func.coalesce(func.sum(JournalLine.credit), 0))
         .join(Journal, Journal.id == JournalLine.journal_id).where(JournalLine.org_id == org_id))
    if until is not None:
        q = q.where(Journal.date <= until)
    if since is not None:
        q = q.where(Journal.date >= since)
    if accounts is not None:
        q = q.where(JournalLine.account_id.in_(accounts or [uuid.uuid4()]))
    return {a: (int(d), int(c)) for a, d, c in db.execute(q.group_by(JournalLine.account_id))}


def natural(a: Account, debit: int, credit: int) -> int:
    """An account's balance the way it is read: assets and expenses debit minus credit, the others credit minus debit."""
    return debit - credit if a.type in ("asset", "expense") else credit - debit


def year_start(b: Business, day: date) -> date:
    """The first day of the business's financial year that holds this day."""
    start = date(day.year, b.fiscal_start_month, 1)
    return start if start <= day else date(day.year - 1, b.fiscal_start_month, 1)


def check_detail(kind: str, detail: str) -> None:
    if kind not in DETAILS or detail not in DETAILS[kind]:
        raise problem(422, "invalid", "detail")


def next_code(db: Session, org_id: uuid.UUID, kind: str) -> str:
    start = {"asset": 1000, "liability": 2000, "equity": 3000, "income": 4000, "expense": 6000}[kind]
    codes = {c for c in db.scalars(select(Account.code).where(Account.org_id == org_id))}
    n = start
    while str(n) in codes:
        n += 10
    return str(n)


def today() -> date:
    return utcnow().date()
