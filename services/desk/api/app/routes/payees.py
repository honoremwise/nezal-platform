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
from ..models import FundingAccount, Supplier
from ..service import EMAIL, PHONE, clean, payee_detail
from .api import my_desks, problem, tenant_db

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


def supplier_out(s: Supplier) -> dict:
    return {"id": str(s.id), "name": s.name, "kind": s.kind, "bank_name": s.bank_name, "account_number": s.account_number,
            "momo_number": s.momo_number, "tin": s.tin, "phone": s.phone, "email": s.email, "notes": s.notes,
            "is_active": s.is_active, "pay_to": payee_detail(s) or None}


def account_out(a: FundingAccount) -> dict:
    return {"id": str(a.id), "name": a.name, "number": a.number, "currency": a.currency, "is_active": a.is_active}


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


def _apply(s: Supplier, data: dict, where: str = "") -> None:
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
    for key, size in (("bank_name", 120), ("account_number", 60), ("momo_number", 20), ("tin", 30), ("phone", 30), ("notes", 300)):
        setattr(s, key, (clean(data.get(key)) or None) and clean(data.get(key))[:size])
    s.is_active = bool(data.get("is_active", True))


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
    return [supplier_out(s) for s in db.scalars(query.order_by(Supplier.name).limit(1000))]


@router.post("/suppliers", status_code=201)
def add_supplier(data: SupplierIn, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    if _same_name(db, person, data.name):
        raise problem(409, "duplicate_name", "name")
    s = Supplier(id=uuid.uuid4(), org_id=person.org_id)
    _apply(s, data.model_dump())
    db.add(s)
    db.commit()
    return supplier_out(s)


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
    _apply(s, data.model_dump())
    db.commit()
    return supplier_out(s)


@router.delete("/suppliers/{supplier_id}", status_code=204)
def remove_supplier(supplier_id: uuid.UUID, person: Person = Depends(finance), db: Session = Depends(tenant_db)):
    """Requests already sent keep the name and payment details they had."""
    db.delete(_supplier(db, person, supplier_id))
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
    added = updated = 0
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
            _apply(s, {**got, "name": got["name"][:160], "is_active": True})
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
    db.commit()
    return {"added": added, "updated": updated, "skipped": skipped[:100], "skipped_count": len(skipped)}


# ---------- funding accounts (sources of funds) ----------

class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    number: str | None = Field(default=None, max_length=60)
    currency: str = Field(default="RWF", min_length=3, max_length=3)
    is_active: bool = True


@router.get("/funding-accounts")
def list_accounts(everyone: bool = False, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(FundingAccount).where(FundingAccount.org_id == person.org_id)
    if not (everyone and can_edit(db, person)):
        query = query.where(FundingAccount.is_active.is_(True))
    return [account_out(a) for a in db.scalars(query.order_by(FundingAccount.name))]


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
    a.name, a.number, a.currency, a.is_active = name, clean(data.number), data.currency.upper(), data.is_active
    db.commit()
    return account_out(a)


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
    db.delete(_account(db, person, account_id))
    db.commit()
    return Response(status_code=204)
