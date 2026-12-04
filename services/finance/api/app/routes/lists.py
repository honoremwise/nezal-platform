"""The lists the books use: the chart of accounts (with each account's balance), VAT rates, customers and vendors
(with what they owe or are owed), and products and services."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Account, Bill, Business, Contact, Invoice, Item, JournalLine, TaxRate
from ..service import (
    EMAIL,
    audit,
    balances,
    check_detail,
    clean,
    natural,
    next_code,
    problem,
    today,
)
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


# ---------- the chart of accounts ----------

def account_out(a: Account, bal: tuple[int, int] | None = None) -> dict:
    d, c = bal or (0, 0)
    return {"id": str(a.id), "code": a.code, "name": a.name, "type": a.type, "detail": a.detail, "key": a.key,
            "description": a.description, "bank_number": a.bank_number, "is_active": a.is_active, "balance": natural(a, d, c)}


@router.get("/accounts")
def accounts(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The chart of accounts in code order, each with its balance today."""
    bal = balances(db, person.org_id, until=today())
    rows = db.scalars(select(Account).where(Account.org_id == person.org_id).order_by(Account.code))
    return [account_out(a, bal.get(a.id)) for a in rows]


class AccountIn(BaseModel):
    code: str | None = Field(default=None, max_length=10)
    name: str = Field(min_length=1, max_length=120)
    type: Literal["asset", "liability", "equity", "income", "expense"]
    detail: str = Field(min_length=1, max_length=30)
    description: str | None = Field(default=None, max_length=300)
    bank_number: str | None = Field(default=None, max_length=60)
    is_active: bool = True


def _same(db: Session, org_id, field, value, but=None) -> bool:
    q = select(Account.id).where(Account.org_id == org_id, field == value)
    if but:
        q = q.where(Account.id != but)
    return db.scalar(q) is not None


@router.post("/accounts", status_code=201)
def add_account(data: AccountIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    check_detail(data.type, data.detail)
    code = clean(data.code) or next_code(db, person.org_id, data.type)
    if _same(db, person.org_id, Account.code, code):
        raise problem(409, "code_taken", "code")
    a = Account(org_id=person.org_id, code=code, name=data.name.strip(), type=data.type, detail=data.detail,
                description=clean(data.description), bank_number=clean(data.bank_number), is_active=data.is_active)
    db.add(a)
    audit(db, person.org_id, person.email, who(person), "account.added", f"{code} {a.name}")
    db.commit()
    return account_out(a)


@router.put("/accounts/{account_id}")
def edit_account(account_id: uuid.UUID, data: AccountIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Accounts with postings keep their type (their history would change meaning); the accounts the books use by
    themselves stay on."""
    a = db.get(Account, account_id)
    if a is None or a.org_id != person.org_id:
        raise problem(404, "not_found")
    check_detail(data.type, data.detail)
    used = db.scalar(select(JournalLine.id).where(JournalLine.account_id == a.id).limit(1)) is not None
    if used and data.type != a.type:
        raise problem(409, "account_used", "type")
    if a.key and (not data.is_active or data.detail != a.detail):
        raise problem(409, "system_account", "detail")
    code = clean(data.code) or a.code
    if _same(db, person.org_id, Account.code, code, a.id):
        raise problem(409, "code_taken", "code")
    a.code, a.name, a.type, a.detail = code, data.name.strip(), data.type, data.detail
    a.description, a.bank_number, a.is_active = clean(data.description), clean(data.bank_number), data.is_active
    audit(db, person.org_id, person.email, who(person), "account.changed", f"{a.code} {a.name}")
    db.commit()
    return account_out(a, balances(db, person.org_id, until=today(), accounts=[a.id]).get(a.id))


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(account_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Only an account never used goes; others are switched off."""
    a = db.get(Account, account_id)
    if a is None or a.org_id != person.org_id:
        raise problem(404, "not_found")
    if a.key or db.scalar(select(JournalLine.id).where(JournalLine.account_id == a.id).limit(1)):
        raise problem(409, "account_used")
    audit(db, person.org_id, person.email, who(person), "account.removed", f"{a.code} {a.name}")
    db.delete(a)
    db.commit()
    return Response(status_code=204)


# ---------- VAT rates ----------

class TaxIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    rate: float = Field(ge=0, le=100)  # percent
    is_active: bool = True


def tax_out(t: TaxRate) -> dict:
    return {"id": str(t.id), "name": t.name, "rate": t.rate / 100, "is_active": t.is_active}


@router.get("/taxes")
def taxes(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [tax_out(t) for t in db.scalars(select(TaxRate).where(TaxRate.org_id == person.org_id).order_by(TaxRate.rate.desc(), TaxRate.name))]


@router.post("/taxes", status_code=201)
def add_tax(data: TaxIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    if db.scalar(select(TaxRate.id).where(TaxRate.org_id == person.org_id, TaxRate.name == data.name.strip())):
        raise problem(409, "duplicate_name", "name")
    t = TaxRate(org_id=person.org_id, name=data.name.strip(), rate=round(data.rate * 100), is_active=data.is_active)
    db.add(t)
    audit(db, person.org_id, person.email, who(person), "tax.added", t.name, rate=data.rate)
    db.commit()
    return tax_out(t)


@router.put("/taxes/{tax_id}")
def edit_tax(tax_id: uuid.UUID, data: TaxIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A rate already used is not changed (past invoices keep the VAT they had): add a new one and switch this off."""
    t = db.get(TaxRate, tax_id)
    if t is None or t.org_id != person.org_id:
        raise problem(404, "not_found")
    from ..models import BillLine, InvoiceLine

    used = any(db.scalar(select(m.id).where(m.tax_rate_id == t.id).limit(1)) for m in (InvoiceLine, BillLine))
    if used and round(data.rate * 100) != t.rate:
        raise problem(409, "tax_used", "rate")
    t.name, t.rate, t.is_active = data.name.strip(), round(data.rate * 100), data.is_active
    audit(db, person.org_id, person.email, who(person), "tax.changed", t.name, rate=data.rate, is_active=data.is_active)
    db.commit()
    return tax_out(t)


# ---------- customers and vendors ----------

class ContactIn(BaseModel):
    kind: Literal["customer", "vendor", "both"]
    name: str = Field(min_length=1, max_length=160)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=30)
    tin: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=300)
    terms_days: int = Field(default=30, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=500)
    is_active: bool = True
    currency: str | None = Field(default=None, min_length=3, max_length=3)  # their invoices and bills in this currency
    group_company_id: uuid.UUID | None = None  # another company of the group (left as it is when not sent)


def owed(db: Session, org_id: uuid.UUID) -> dict[uuid.UUID, tuple[int, int, int]]:
    """Per contact: what they owe us (open invoices), what we owe them (open bills), and how much of it is late."""
    out: dict[uuid.UUID, list[int]] = {}
    now = today()
    for model, i in ((Invoice, 0), (Bill, 1)):
        for cid, total, paid, due in db.execute(select(model.contact_id, model.total, model.paid, model.due_date)
                                                 .where(model.org_id == org_id, model.status == "open")):
            row = out.setdefault(cid, [0, 0, 0])
            row[i] += total - paid
            if due < now:
                row[2] += total - paid
    return {k: tuple(v) for k, v in out.items()}


def contact_out(c: Contact, money: tuple[int, int, int] | None = None) -> dict:
    receivable, payable, late = money or (0, 0, 0)
    return {"id": str(c.id), "kind": c.kind, "name": c.name, "email": c.email, "phone": c.phone, "tin": c.tin,
            "address": c.address, "terms_days": c.terms_days, "notes": c.notes, "is_active": c.is_active, "currency": c.currency,
            "group_company_id": str(c.group_company_id) if c.group_company_id else None, "receivable": receivable, "payable": payable, "overdue": late}


@router.get("/contacts")
def contacts(kind: Literal["customer", "vendor", "all"] = "all", q: str = "", person: Person = Depends(current_person),
             db: Session = Depends(tenant_db)):
    query = select(Contact).where(Contact.org_id == person.org_id)
    if kind != "all":
        query = query.where(Contact.kind.in_((kind, "both")))
    if q.strip():
        query = query.where(Contact.name.ilike(f"%{q.strip()[:80]}%"))
    money = owed(db, person.org_id)
    return [contact_out(c, money.get(c.id)) for c in db.scalars(query.order_by(Contact.name).limit(2000))]


def _apply_contact(db: Session, person: Person, c: Contact, data: ContactIn) -> None:
    name = data.name.strip()
    q = select(Contact.id).where(Contact.org_id == person.org_id, func.lower(Contact.name) == name.lower())
    if c.id:
        q = q.where(Contact.id != c.id)
    if db.scalar(q):
        raise problem(409, "duplicate_name", "name")
    email = (clean(data.email) or "").lower() or None
    if email and not EMAIL.match(email):
        raise problem(422, "invalid", "email")
    c.kind, c.name, c.email, c.phone, c.tin = data.kind, name, email, clean(data.phone), clean(data.tin)
    c.address, c.terms_days, c.notes, c.is_active = clean(data.address), data.terms_days, clean(data.notes), data.is_active
    from ..currency import CURRENCIES

    currency = (data.currency or "").upper() or None
    if currency and currency not in CURRENCIES:
        raise problem(422, "invalid", "currency")
    c.currency = None if currency == db.get(Business, person.org_id).currency else currency
    if "group_company_id" in data.model_fields_set:
        if data.group_company_id == person.org_id:
            raise problem(422, "invalid", "group_company_id")
        c.group_company_id = data.group_company_id


@router.post("/contacts", status_code=201)
def add_contact(data: ContactIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    c = Contact(org_id=person.org_id)
    _apply_contact(db, person, c, data)
    db.add(c)
    db.flush()
    audit(db, person.org_id, person.email, who(person), "contact.saved", c.name, kind=c.kind, ref=f"/api/contacts/{c.id}", id=str(c.id))
    db.commit()
    return contact_out(c)


@router.put("/contacts/{contact_id}")
def edit_contact(contact_id: uuid.UUID, data: ContactIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    c = db.get(Contact, contact_id)
    if c is None or c.org_id != person.org_id:
        raise problem(404, "not_found")
    _apply_contact(db, person, c, data)
    audit(db, person.org_id, person.email, who(person), "contact.saved", c.name, kind=c.kind, ref=f"/api/contacts/{c.id}", id=str(c.id))
    db.commit()
    return contact_out(c, owed(db, person.org_id).get(c.id))


@router.get("/contacts/{contact_id}")
def contact(contact_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A customer or vendor with their invoices and bills, newest first."""
    from .documents import doc_row

    c = db.get(Contact, contact_id)
    if c is None or c.org_id != person.org_id:
        raise problem(404, "not_found")
    invoices = db.scalars(select(Invoice).where(Invoice.contact_id == c.id).order_by(Invoice.date.desc(), Invoice.number.desc()).limit(200))
    bills = db.scalars(select(Bill).where(Bill.contact_id == c.id).order_by(Bill.date.desc(), Bill.number.desc()).limit(200))
    return {**contact_out(c, owed(db, person.org_id).get(c.id)), "invoices": [doc_row(d) for d in invoices],
            "bills": [doc_row(d) for d in bills]}


# ---------- products and services ----------

class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    kind: Literal["service", "product"] = "service"
    description: str | None = Field(default=None, max_length=300)
    sale_price: int | None = Field(default=None, ge=0, le=10**13)
    purchase_price: int | None = Field(default=None, ge=0, le=10**13)
    income_account_id: uuid.UUID | None = None
    expense_account_id: uuid.UUID | None = None
    tax_rate_id: uuid.UUID | None = None
    is_active: bool = True
    track_stock: bool = False  # keep its stock here (quantity, average cost)
    sku: str | None = Field(default=None, max_length=40)
    reorder_level: float | None = Field(default=None, ge=0, le=10**9)


def item_out(i: Item) -> dict:
    return {"id": str(i.id), "name": i.name, "kind": i.kind, "description": i.description, "sale_price": i.sale_price,
            "purchase_price": i.purchase_price, "income_account_id": str(i.income_account_id) if i.income_account_id else None,
            "expense_account_id": str(i.expense_account_id) if i.expense_account_id else None,
            "tax_rate_id": str(i.tax_rate_id) if i.tax_rate_id else None, "is_active": i.is_active,
            "track_stock": i.track_stock, "sku": i.sku, "on_hand": float(i.on_hand or 0), "stock_value": i.stock_value or 0,
            "reorder_level": float(i.reorder_level) if i.reorder_level is not None else None, "linked": i.linked}


@router.get("/items")
def items(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [item_out(i) for i in db.scalars(select(Item).where(Item.org_id == person.org_id).order_by(Item.name))]


def _apply_item(db: Session, person: Person, i: Item, data: ItemIn) -> None:
    from ..service import account_of

    name = data.name.strip()
    q = select(Item.id).where(Item.org_id == person.org_id, func.lower(Item.name) == name.lower())
    if i.id:
        q = q.where(Item.id != i.id)
    if db.scalar(q):
        raise problem(409, "duplicate_name", "name")
    if data.income_account_id:
        account_of(db, person.org_id, data.income_account_id, "income_account_id", types=("income",))
    if data.expense_account_id:
        account_of(db, person.org_id, data.expense_account_id, "expense_account_id", types=("expense", "asset"))
    if data.tax_rate_id:
        t = db.get(TaxRate, data.tax_rate_id)
        if t is None or t.org_id != person.org_id:
            raise problem(422, "invalid", "tax_rate_id")
    i.name, i.kind, i.description = name, data.kind, clean(data.description)
    i.sale_price, i.purchase_price = data.sale_price, data.purchase_price
    i.income_account_id, i.expense_account_id, i.tax_rate_id = data.income_account_id, data.expense_account_id, data.tax_rate_id
    i.is_active = data.is_active
    if data.track_stock and (i.linked or "").startswith("pos:"):
        raise problem(409, "stock_in_pos", "track_stock")  # its stock is kept by the till
    if data.track_stock and data.kind != "product":
        raise problem(422, "stock_for_products", "track_stock")
    if not data.track_stock and i.track_stock and (i.on_hand or 0) != 0:
        raise problem(409, "stock_not_empty", "track_stock")
    i.track_stock = data.track_stock
    i.sku = clean(data.sku)
    from decimal import Decimal

    i.reorder_level = Decimal(str(data.reorder_level)) if data.reorder_level is not None else None


@router.post("/items", status_code=201)
def add_item(data: ItemIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    i = Item(org_id=person.org_id)
    _apply_item(db, person, i, data)
    db.add(i)
    db.commit()
    return item_out(i)


@router.put("/items/{item_id}")
def edit_item(item_id: uuid.UUID, data: ItemIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    i = db.get(Item, item_id)
    if i is None or i.org_id != person.org_id:
        raise problem(404, "not_found")
    _apply_item(db, person, i, data)
    db.commit()
    return item_out(i)

