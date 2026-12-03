"""Who the company pays and where the money comes from, for payment requests.

Suppliers and beneficiaries (with their bank account or MoMo number) are added one by one or uploaded from a
spreadsheet (CSV or Excel), and funding accounts are the sources of funds. Administrators and the desks' agents
(finance) look after both lists; everyone signed in picks from them when filling in a payment request.
"""

import csv
import io
import uuid
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import FundingAccount, Supplier, Ticket, utcnow
from ..service import EMAIL, PHONE, audit, clean, is_paid, payee_detail, total_of
from .api import my_desks, problem, tenant_db, who

router = APIRouter(prefix="/api")
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 2000

# The columns of an uploaded list, by the names people give them (lower case, spaces and signs left out).
COLUMNS = {
    "name": ("name", "supplier", "suppliername", "beneficiary", "beneficiaryname", "fullname", "company", "payee"),
    "kind": ("kind", "type", "category"),
    "bank_name": ("bank", "bankname"),
    "account_number": ("account", "accountnumber", "accountno", "bankaccount", "bankaccountnumber", "iban"),
    "momo_number": ("momo", "momonumber", "mobilemoney", "mobilemoneynumber", "momocode"),
    "tin": ("tin", "taxnumber", "taxid", "vat", "vatnumber"),
    "phone": ("phone", "phonenumber", "telephone", "tel", "mobile"),
    "email": ("email", "emailaddress", "mail"),
    "notes": ("notes", "note", "comment", "comments", "description"),
}
TEMPLATE = "name,kind,bank_name,account_number,momo_number,tin,phone,email,notes\n" \
           "Kigali Office Supplies Ltd,supplier,Bank of Kigali,000400012345,,101234567,+250788000111,sales@kos.rw,Paper and ink\n" \
           "Jean Uwimana,beneficiary,,,0788123456,,+250788123456,,Driver\n"


def finance(person: Person = Depends(current_person), db: Session = Depends(tenant_db)) -> Person:
    """Administrators and the desks' agents look after the lists."""
    if not person.can_manage and not my_desks(db, person):
        raise problem(403, "agents_only")
    return person


def can_edit(db: Session, person: Person) -> bool:
    return person.can_manage or bool(my_desks(db, person))


PAY_FIELDS = ("bank_name", "account_number", "momo_number")


def supplier_out(s: Supplier, me: str | None = None) -> dict:
    out = {"id": str(s.id), "name": s.name, "kind": s.kind, "bank_name": s.bank_name, "account_number": s.account_number,
           "momo_number": s.momo_number, "tin": s.tin, "phone": s.phone, "email": s.email, "notes": s.notes,
           "is_active": s.is_active, "pay_to": payee_detail(s) or None}
    if s.pending:
        out["pending"] = {**s.pending, "by": s.pending_by, "pay_to": payee_detail(Supplier(**s.pending)) or None,
                          "can_confirm": bool(me and me != s.pending_by)}
    return out


def spending(db: Session, a: FundingAccount) -> dict:
    """What the account's payment requests use of its budget year: paid, and approved or waiting (committed)."""
    year = a.budget_year or utcnow().year
    spent = committed = 0
    for t in db.scalars(select(Ticket).where(Ticket.org_id == a.org_id, Ticket.answers.contains([{"kind": "account", "ref": str(a.id)}]))):
        total = total_of(t) or 0
        if is_paid(t):
            if str(t.payment["paid"]["on"])[:4] == str(year):
                spent += total
        elif t.status in ("approval", "changes", "new", "open", "waiting") and t.created_at.year == year:
            committed += total
    return {"year": year, "spent": spent, "committed": committed,
            "left": (a.budget - spent - committed) if a.budget is not None else None}


def account_out(a: FundingAccount, db: Session | None = None) -> dict:
    out = {"id": str(a.id), "name": a.name, "number": a.number, "currency": a.currency, "is_active": a.is_active,
           "budget": a.budget, "budget_year": a.budget_year}
    if db is not None:
        out.update(spending(db, a))
    return out


# ---------- suppliers and beneficiaries ----------

class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["supplier", "beneficiary"] = "supplier"
    bank_name: str | None = Field(default=None, max_length=120)
    account_number: str | None = Field(default=None, max_length=60)
    momo_number: str | None = Field(default=None, max_length=20)
    tin: str | None = Field(default=None, max_length=30)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)
    notes: str | None = Field(default=None, max_length=300)
    is_active: bool = True


def _apply(s: Supplier, data: dict, where: str = "", me: str | None = None) -> bool:
    """Sets the supplier's details. A change to the bank or MoMo details of a supplier already paid somewhere waits for
    a second person (returns True): until then payments go where they went."""
    name = clean(data.get("name"))
    if not name:
        raise problem(422, "invalid", f"{where}name")
    email = (clean(data.get("email")) or "").lower() or None
    if email and not EMAIL.match(email):
        raise problem(422, "invalid", f"{where}email")
    for key in ("phone", "momo_number"):
        value = clean(data.get(key))
        if value and not PHONE.match(value):
            raise problem(422, "invalid", f"{where}{key}")
    s.name, s.kind, s.email = name[:160], data.get("kind") or "supplier", email
    sizes = {"bank_name": 120, "account_number": 60, "momo_number": 20, "tin": 30, "phone": 30, "notes": 300}
    value = {k: (clean(data.get(k)) or None) and clean(data.get(k))[:n] for k, n in sizes.items()}
    had = any(getattr(s, k) for k in PAY_FIELDS)
    new_pay = {k: value[k] for k in PAY_FIELDS}
    waits = had and me is not None and new_pay != {k: getattr(s, k) for k in PAY_FIELDS}
    for k in sizes:
        if k not in PAY_FIELDS or not waits:
            setattr(s, k, value[k])
    if waits:
        s.pending, s.pending_by = new_pay, me
    s.is_active = bool(data.get("is_active", True))
    return waits


def _same_name(db: Session, person: Person, name: str, but: uuid.UUID | None = None) -> Supplier | None:
    q = select(Supplier).where(Supplier.org_id == person.org_id, func.lower(Supplier.name) == name.strip().lower())
    if but:
        q = q.where(Supplier.id != but)
    return db.scalar(q)


@router.get("/suppliers")
def list_suppliers(q: str = "", everyone: bool = False, person: Person = Depends(current_person),
                   db: Session = Depends(tenant_db)):
    """The suppliers and beneficiaries to pick from (the switched-off ones too, for those who look after the list)."""
    query = select(Supplier).where(Supplier.org_id == person.org_id)
    if not (everyone and can_edit(db, person)):
        query = query.where(Supplier.is_active.is_(True))
    if q.strip():
        like = f"%{q.strip()[:80]}%"
        query = query.where(Supplier.name.ilike(like) | Supplier.account_number.ilike(like) | Supplier.momo_number.ilike(like))
    me = person.email.lower()
    return [supplier_out(s, me) for s in db.scalars(query.order_by(Supplier.name).limit(1000))]


@router.post("/suppliers", status_code=201)
def add_supplier(data: SupplierIn, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    if _same_name(db, person, data.name):
        raise problem(409, "duplicate_name", "name")
    s = Supplier(id=uuid.uuid4(), org_id=person.org_id)
    _apply(s, data.model_dump())
    db.add(s)
    audit(db, person.org_id, person.email, who(person), "supplier.added", s.name, pay_to=payee_detail(s))
    db.commit()
    return supplier_out(s, person.email.lower())


def _supplier(db: Session, person: Person, supplier_id: uuid.UUID) -> Supplier:
    s = db.scalar(select(Supplier).where(Supplier.id == supplier_id, Supplier.org_id == person.org_id))
    if s is None:
        raise problem(404, "not_found")
    return s


@router.put("/suppliers/{supplier_id}")
def update_supplier(supplier_id: uuid.UUID, data: SupplierIn, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    s = _supplier(db, person, supplier_id)
    if _same_name(db, person, data.name, s.id):
        raise problem(409, "duplicate_name", "name")
    me = person.email.lower()
    if _apply(s, data.model_dump(), me=me):
        audit(db, person.org_id, me, who(person), "supplier.payment_details_asked", s.name,
              before=payee_detail(s), after=payee_detail(Supplier(**s.pending)))
    else:
        audit(db, person.org_id, me, who(person), "supplier.changed", s.name)
    db.commit()
    return supplier_out(s, me)


class ConfirmIn(BaseModel):
    confirm: bool


@router.post("/suppliers/{supplier_id}/confirm")
def confirm_details(supplier_id: uuid.UUID, data: ConfirmIn, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    """A second person confirms (or refuses) new payment details: the one who asked for them cannot."""
    s = _supplier(db, person, supplier_id)
    me = person.email.lower()
    if not s.pending:
        raise problem(409, "nothing_to_confirm")
    if s.pending_by == me:
        raise problem(403, "confirm_other_person")
    before = payee_detail(s)
    if data.confirm:
        for k in PAY_FIELDS:
            setattr(s, k, s.pending.get(k))
    audit(db, person.org_id, me, who(person), "supplier.payment_details_confirmed" if data.confirm else "supplier.payment_details_refused",
          s.name, before=before, after=payee_detail(Supplier(**s.pending)), asked_by=s.pending_by)
    s.pending, s.pending_by = {}, None
    db.commit()
    return supplier_out(s, me)


@router.delete("/suppliers/{supplier_id}", status_code=204)
def remove_supplier(supplier_id: uuid.UUID, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    """Requests already sent keep the name and payment details they had."""
    s = _supplier(db, person, supplier_id)
    audit(db, person.org_id, person.email, who(person), "supplier.removed", s.name, pay_to=payee_detail(s))
    db.delete(s)
    db.commit()
    return Response(status_code=204)


@router.get("/suppliers/template.csv")
def supplier_template(person: Person = Depends(current_person)):
    return Response(TEMPLATE, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="suppliers.csv"'})


def _rows(name: str, data: bytes) -> list[list[str]]:
    """The cells of an uploaded CSV or Excel file, as text."""
    if name.lower().endswith((".xlsx", ".xlsm")) or data[:2] == b"PK":
        try:
            from openpyxl import load_workbook

            sheet = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
            return [["" if c is None else (str(int(c)) if isinstance(c, float) and c == int(c) else str(c)) for c in row]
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
    return [row for row in csv.reader(io.StringIO(text), dialect)]


def _kind(text: str) -> str:
    return "beneficiary" if text.strip().lower().startswith(("benef", "person", "individual", "staff", "employee")) else "supplier"


@router.post("/suppliers/import")
async def import_suppliers(request: Request, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    """A list uploaded as it is (the body), its file name in X-File-Name: the first row names the columns.
    Suppliers already in the list (the same name) get the new details; rows that cannot be read are reported."""
    if int(request.headers.get("content-length") or 0) > MAX_IMPORT_BYTES:
        raise problem(413, "file_too_big")
    data = await request.body()
    if len(data) > MAX_IMPORT_BYTES:
        raise problem(413, "file_too_big")
    rows = [r for r in _rows(unquote(request.headers.get("x-file-name") or ""), data) if any(str(c).strip() for c in r)]
    if not rows:
        raise problem(422, "empty_file")
    if len(rows) > MAX_IMPORT_ROWS + 1:
        raise problem(422, "too_many_rows")
    heads = ["".join(ch for ch in str(h).lower() if ch.isalnum()) for h in rows[0]]
    at = {key: next((i for i, h in enumerate(heads) if h in names), None) for key, names in COLUMNS.items()}
    if at["name"] is None:
        raise problem(422, "name_column_missing")
    added = updated = waiting = 0
    skipped: list[dict] = []
    seen: set[str] = set()
    for n, row in enumerate(rows[1:], start=2):
        got = {key: (str(row[i]).strip() if i is not None and i < len(row) else "") for key, i in at.items()}
        got["kind"] = _kind(got["kind"])
        if not got["name"]:
            skipped.append({"row": n, "reason": "name_missing"})
            continue
        if got["name"].lower() in seen:
            skipped.append({"row": n, "reason": "duplicate_name"})
            continue
        s = _same_name(db, person, got["name"])
        fresh = s is None
        if fresh:
            s = Supplier(id=uuid.uuid4(), org_id=person.org_id)
        else:
            got = {k: v or getattr(s, k) for k, v in got.items()}  # empty cells keep what was there
        try:
            if _apply(s, {**got, "name": got["name"][:160], "is_active": True}, me=None if fresh else person.email.lower()):
                waiting += 1
        except HTTPException as e:  # a bad email or phone number (checked before anything changes): reported, the rest goes on
            skipped.append({"row": n, "reason": f"invalid_{(e.detail or {}).get('field', 'value')}"})
            continue
        seen.add(got["name"].lower())
        if fresh:
            db.add(s)
            added += 1
        else:
            updated += 1
        db.flush()
    audit(db, person.org_id, person.email, who(person), "supplier.imported", unquote(request.headers.get("x-file-name") or "list")[:200],
          added=added, updated=updated, skipped=len(skipped), waiting=waiting)
    db.commit()
    return {"added": added, "updated": updated, "waiting": waiting, "skipped": skipped[:100], "skipped_count": len(skipped)}


# ---------- funding accounts (sources of funds) ----------

class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    number: str | None = Field(default=None, max_length=60)
    currency: str = Field(default="RWF", min_length=3, max_length=3)
    is_active: bool = True
    budget: int | None = Field(default=None, ge=0, le=10**13)
    budget_year: int | None = Field(default=None, ge=2020, le=2100)


@router.get("/funding-accounts")
def list_accounts(everyone: bool = False, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(FundingAccount).where(FundingAccount.org_id == person.org_id)
    if not (everyone and can_edit(db, person)):
        query = query.where(FundingAccount.is_active.is_(True))
    return [account_out(a, db) for a in db.scalars(query.order_by(FundingAccount.name))]


def _account(db: Session, person: Person, account_id: uuid.UUID) -> FundingAccount:
    a = db.scalar(select(FundingAccount).where(FundingAccount.id == account_id, FundingAccount.org_id == person.org_id))
    if a is None:
        raise problem(404, "not_found")
    return a


def _save_account(db: Session, person: Person, a: FundingAccount, data: AccountIn) -> dict:
    name = clean(data.name)
    if not name:
        raise problem(422, "invalid", "name")
    if db.scalar(select(FundingAccount.id).where(FundingAccount.org_id == person.org_id, FundingAccount.name == name,
                                                 FundingAccount.id != a.id)):
        raise problem(409, "duplicate_name", "name")
    before = (a.name, a.budget)
    a.name, a.number, a.currency, a.is_active = name, clean(data.number), data.currency.upper(), data.is_active
    a.budget = data.budget
    a.budget_year = (data.budget_year or utcnow().year) if data.budget is not None else None
    audit(db, person.org_id, person.email, who(person), "account.saved", name,
          **({"budget": a.budget, "budget_year": a.budget_year} if (before[1] != a.budget) else {}))
    db.commit()
    return account_out(a, db)


@router.post("/funding-accounts", status_code=201)
def add_account(data: AccountIn, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    a = FundingAccount(id=uuid.uuid4(), org_id=person.org_id)
    db.add(a)
    return _save_account(db, person, a, data)


@router.put("/funding-accounts/{account_id}")
def update_account(account_id: uuid.UUID, data: AccountIn, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    return _save_account(db, person, _account(db, person, account_id), data)


@router.delete("/funding-accounts/{account_id}", status_code=204)
def remove_account(account_id: uuid.UUID, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    a = _account(db, person, account_id)
    audit(db, person.org_id, person.email, who(person), "account.removed", a.name)
    db.delete(a)
    db.commit()
    return Response(status_code=204)
