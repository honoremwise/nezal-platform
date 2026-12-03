"""Moving in: the chart of accounts, customers and vendors, products and services (with stock on hand), the opening
trial balance, and the invoices and bills still open, from QuickBooks exports or any spreadsheet (CSV or Excel).

Columns are found by their names (QuickBooks Online's and the usual ones, in any order). preview=true reads the file and
says what would happen, changing nothing; then the same file is sent again without preview. Rows already there (same
name, same number) are left as they are. Opening amounts go against "Opening balances": the open invoices and bills
make up the receivable and payable, so the trial balance's receivable and payable lines are left out.
"""

import re
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal

from urllib.parse import unquote

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import stock
from ..auth import Person
from ..models import Account, Bill, BillLine, Business, Contact, Invoice, InvoiceLine, Item
from ..service import audit, by_key, clean, next_code, post, problem
from .api import bookkeeper, tenant_db, who
from .banking import _rows

router = APIRouter(prefix="/api")
What = Literal["accounts", "contacts", "items", "opening", "invoices", "bills"]
BIGGEST = 5 * 1024 * 1024

COLUMNS = {
    "name": ("name", "account", "accountname", "fullname", "displayname", "customer", "vendor", "customerfullname", "vendorname",
             "company", "companyname", "productservicename", "productservice", "itemname", "item", "payee"),
    "code": ("code", "number", "accountnumber", "accountno", "acctnum"),
    "type": ("type", "accounttype", "itemtype"),
    "detail": ("detailtype",),
    "description": ("description", "salesdescription", "memo"),
    "email": ("email", "emailaddress", "mainemail"),
    "phone": ("phone", "phonenumber", "mobile", "mainphone", "phonenumbers"),
    "tin": ("tin", "taxid", "taxnumber", "taxregistrationnumber", "vatnumber", "taxregno"),
    "address": ("address", "billingaddress", "billingstreet", "street", "billaddress"),
    "terms": ("terms", "paymentterms"),
    "currency": ("currency",),
    "price": ("salespricerate", "salesprice", "price", "rate", "saleprice", "unitprice"),
    "cost": ("purchasecost", "cost", "purchaseprice", "costprice"),
    "sku": ("sku",),
    "qty": ("qtyonhand", "quantityonhand", "onhand", "quantity", "qty", "stock"),
    "debit": ("debit", "debits", "dr"),
    "credit": ("credit", "credits", "cr"),
    "balance": ("balance", "amount"),
    "doc": ("num", "no", "invoiceno", "invoicenumber", "billno", "billnumber", "refno", "reference", "docnum"),
    "date": ("date", "invoicedate", "billdate", "txndate", "transactiondate"),
    "due": ("duedate", "due"),
    "open": ("openbalance", "balancedue", "amountdue", "open", "remaining", "total", "amount"),
}

# QuickBooks account types (and plain ones) -> type, detail
TYPES = {
    "bank": ("asset", "bank"), "cash": ("asset", "cash"), "accountsreceivable": ("asset", "receivable"),
    "accountsreceivablear": ("asset", "receivable"), "othercurrentassets": ("asset", "current_asset"),
    "othercurrentasset": ("asset", "current_asset"), "currentasset": ("asset", "current_asset"), "inventory": ("asset", "current_asset"),
    "fixedassets": ("asset", "fixed_asset"), "fixedasset": ("asset", "fixed_asset"), "otherassets": ("asset", "current_asset"),
    "otherasset": ("asset", "current_asset"), "asset": ("asset", "current_asset"),
    "accountspayable": ("liability", "payable"), "accountspayableap": ("liability", "payable"), "creditcard": ("liability", "current_liability"),
    "othercurrentliabilities": ("liability", "current_liability"), "othercurrentliability": ("liability", "current_liability"),
    "longtermliabilities": ("liability", "long_term_liability"), "longtermliability": ("liability", "long_term_liability"),
    "liability": ("liability", "current_liability"), "equity": ("equity", "equity"),
    "income": ("income", "income"), "revenue": ("income", "income"), "otherincome": ("income", "other_income"),
    "costofgoodssold": ("expense", "cost_of_sales"), "costofsales": ("expense", "cost_of_sales"),
    "expenses": ("expense", "expense"), "expense": ("expense", "expense"), "otherexpense": ("expense", "other_expense"),
    "otherexpenses": ("expense", "other_expense"),
}


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _amount(text) -> Decimal | None:
    t = str(text or "").strip().replace(",", "").replace(" ", "")
    if not t:
        return None
    negative = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    t = re.sub(r"[^0-9.\-]", "", t)
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    return -v if negative else v


def _date(text) -> date | None:
    t = str(text or "").strip()
    if not t:
        return None
    if re.fullmatch(r"\d{4,6}(\.0)?", t):  # an Excel day number
        return date(1899, 12, 30) + timedelta(days=int(float(t)))
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d %H:%M:%S", "%d %b %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def _terms(text) -> int | None:
    found = re.search(r"(\d{1,3})", str(text or ""))
    return int(found.group(1)) if found else (0 if "receipt" in str(text or "").lower() else None)


def records(name: str, data: bytes) -> tuple[list[dict], list[str]]:
    """The rows as {field: value}, the header found by its names (the first row that names a known column)."""
    rows = [[str(c or "").strip() for c in r] for r in _rows(name, data)]
    rows = [r for r in rows if any(r)]
    known = {alias: field for field, aliases in COLUMNS.items() for alias in aliases}
    for h, head in enumerate(rows[:15]):
        fields = {}
        for k, title in enumerate(head):
            field = known.get(norm(title))
            if field and field not in fields:
                fields[field] = k
        if "name" in fields or ("debit" in fields and "credit" in fields):
            out = [{f: (r[k] if k < len(r) else "") for f, k in fields.items()} | {"_row": h + i + 2} for i, r in enumerate(rows[h + 1:])]
            return [x for x in out if any(v for f, v in x.items() if f != "_row")], list(fields)
    raise problem(422, "no_header", "file")


def _contact(db: Session, org_id: uuid.UUID, name: str, kind: str, create: bool = True) -> Contact | None:
    c = db.scalar(select(Contact).where(Contact.org_id == org_id, func.lower(Contact.name) == name.strip().lower()))
    if c is None and create:
        c = Contact(org_id=org_id, kind=kind, name=name.strip()[:160], terms_days=30, is_active=True)
        db.add(c)
        db.flush()
    elif c is not None and c.kind not in (kind, "both"):
        c.kind = "both"
    return c


def _account(db: Session, org_id: uuid.UUID, code: str, name: str) -> Account | None:
    if code:
        a = db.scalar(select(Account).where(Account.org_id == org_id, Account.code == code))
        if a is not None:
            return a
    return db.scalar(select(Account).where(Account.org_id == org_id, func.lower(Account.name) == name.strip().lower())) if name else None


@router.post("/import/{what}")
async def import_file(what: What, request: Request, preview: bool = False, kind: str = "customer", on: str = "",
                      person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """The file as it is (the body), its name in X-File-Name. kind: customer or vendor (contacts). on: the opening date
    (opening balances, stock on hand; empty: today)."""
    data = await request.body()
    if len(data) > BIGGEST:
        raise problem(413, "file_too_big", "file")
    rows, fields = records(unquote(request.headers.get("x-file-name") or "file.csv"), data)
    day = _date(on) or date.today()
    me = who(person)
    created, existing, skipped, preview_rows = 0, 0, [], []
    org = person.org_id

    def skip(r: dict, reason: str) -> None:
        skipped.append({"row": r["_row"], "reason": reason, "name": r.get("name") or r.get("doc") or ""})

    if what == "accounts":
        for r in rows:
            name = clean(r.get("name"))
            if not name:
                skip(r, "no_name")
                continue
            if _account(db, org, clean(r.get("code")) or "", name):
                existing += 1
                continue
            kind_detail = TYPES.get(norm(r.get("type"))) or TYPES.get(norm(r.get("detail")))
            if kind_detail is None:
                skip(r, "unknown_type")
                continue
            kind, detail = kind_detail
            if detail in ("receivable", "payable"):
                existing += 1  # the books have their own
                continue
            code = clean(r.get("code")) or next_code(db, org, kind)
            db.add(Account(org_id=org, code=code[:10], name=name[:120], type=kind, detail=detail, is_active=True,
                           description=clean(r.get("description"))))
            db.flush()
            created += 1
            preview_rows.append({"code": code, "name": name, "type": kind, "detail": detail})
    elif what == "contacts":
        if kind not in ("customer", "vendor"):
            raise problem(422, "invalid", "kind")
        for r in rows:
            name = clean(r.get("name"))
            if not name:
                skip(r, "no_name")
                continue
            if _contact(db, org, name, kind, create=False) is not None:
                existing += 1
                continue
            c = _contact(db, org, name, kind)
            c.email = (clean(r.get("email")) or "")[:254] or None
            c.phone, c.tin = (clean(r.get("phone")) or "")[:30] or None, (clean(r.get("tin")) or "")[:30] or None
            c.address = (clean(r.get("address")) or "")[:300] or None
            terms = _terms(r.get("terms"))
            c.terms_days = terms if terms is not None and terms <= 365 else 30
            currency = (clean(r.get("currency")) or "").upper()[:3]
            c.currency = currency if len(currency) == 3 and currency != db.get(Business, org).currency else None
            created += 1
            preview_rows.append({"name": name, "email": c.email, "tin": c.tin})
    elif what == "items":
        income = by_key(db, org, "sales")
        for r in rows:
            name = clean(r.get("name"))
            if not name:
                skip(r, "no_name")
                continue
            if db.scalar(select(Item.id).where(Item.org_id == org, func.lower(Item.name) == name.lower())):
                existing += 1
                continue
            t = norm(r.get("type"))
            product = t in ("inventory", "inventorypart", "noninventory", "noninventorypart", "product", "goods")
            price, cost, qty = _amount(r.get("price")), _amount(r.get("cost")), _amount(r.get("qty"))
            item = Item(org_id=org, name=name[:160], kind="product" if product else "service", description=clean(r.get("description")),
                        sale_price=int(price) if price is not None else None, purchase_price=int(cost) if cost is not None else None,
                        income_account_id=income.id, is_active=True, sku=(clean(r.get("sku")) or "")[:40] or None,
                        track_stock=bool(product and t.startswith("inventory")), on_hand=0, stock_value=0)
            db.add(item)
            db.flush()
            if item.track_stock and qty and qty > 0:
                value = stock.money(qty * (cost or Decimal(0)))
                stock.move(db, item, day, "opening", qty, value, me, None, "Imported")
                if value:
                    post(db, org, day, f"Opening stock · {name}", [{"account": stock.stock_account(db, org), "debit": value},
                                                                    {"account": by_key(db, org, "opening"), "credit": value}], me, "stock", item.id)
            created += 1
            preview_rows.append({"name": name, "kind": item.kind, "stock": float(qty or 0) if item.track_stock else None})
    elif what == "opening":
        lines, opening = [], by_key(db, org, "opening")
        for r in rows:
            name = clean(r.get("name")) or ""
            a = _account(db, org, clean(r.get("code")) or "", name)
            debit, credit = _amount(r.get("debit")) or Decimal(0), _amount(r.get("credit")) or Decimal(0)
            if "debit" not in fields and r.get("balance"):
                bal = _amount(r.get("balance")) or Decimal(0)
                debit, credit = (bal, Decimal(0)) if bal >= 0 else (Decimal(0), -bal)
            if not debit and not credit:
                continue
            if norm(name) in ("total", "totals"):
                continue
            if a is None:
                skip(r, "unknown_account")
                continue
            if a.detail in ("receivable", "payable"):
                skip(r, "use_open_documents")
                continue
            if a.key == "opening":
                continue
            lines.append({"account": a, "debit": int(debit), "credit": int(credit), "description": "Opening balance"})
            preview_rows.append({"account": f"{a.code} {a.name}", "debit": int(debit), "credit": int(credit)})
        diff = sum(x["debit"] for x in lines) - sum(x["credit"] for x in lines)
        if diff:
            lines.append({"account": opening, "credit": diff} if diff > 0 else {"account": opening, "debit": -diff})
        if lines:
            post(db, org, day, "Opening balances (imported)", lines, me, "opening")
            created = len(preview_rows)
    else:  # open invoices or bills
        selling = what == "invoices"
        model, line_model = (Invoice, InvoiceLine) if selling else (Bill, BillLine)
        opening = by_key(db, org, "opening")
        other = by_key(db, org, "receivable" if selling else "payable")
        b = db.scalar(select(Business).where(Business.id == org).with_for_update())
        for r in rows:
            name = clean(r.get("name"))
            amount = _amount(r.get("open"))
            if not name or not amount or amount <= 0:
                skip(r, "no_name" if not name else "no_amount")
                continue
            ref = (clean(r.get("doc")) or "")[:80] or None
            contact = _contact(db, org, name, "customer" if selling else "vendor")
            if ref and db.scalar(select(model.id).where(model.org_id == org, model.contact_id == contact.id, model.reference == ref)):
                existing += 1
                continue
            when = _date(r.get("date")) or day
            due = _date(r.get("due")) or when + timedelta(days=contact.terms_days)
            seq = "invoice_seq" if selling else "bill_seq"
            setattr(b, seq, getattr(b, seq) + 1)
            whole = int(amount)
            d = model(org_id=org, number=getattr(b, seq), contact_id=contact.id, contact=contact, date=when, due_date=max(due, when),
                      status="open", reference=ref, notes="Imported: still open when the books moved to Nezal Finance", subtotal=whole,
                      tax=0, total=whole, paid=0, base_total=whole, base_paid=0, created_by=me)
            d.lines.append(line_model(org_id=org, position=0, description=f"Opening balance{f' · {ref}' if ref else ''}", quantity=1,
                                      unit_price=whole, amount=whole, tax=0, account_id=opening.id))
            db.add(d)
            db.flush()
            j = post(db, org, when, f"Opening {'invoice' if selling else 'bill'} {d.number} · {contact.name}",
                     ([{"account": other, "debit": whole}, {"account": opening, "credit": whole}] if selling
                      else [{"account": opening, "debit": whole}, {"account": other, "credit": whole}]), me, "opening", d.id, contact.id)
            d.journal_id = j.id
            created += 1
            preview_rows.append({"contact": name, "reference": ref, "date": when.isoformat(), "amount": whole})
    result = {"what": what, "rows": len(rows), "created": created, "existing": existing, "skipped": skipped, "columns": fields,
              "preview": preview_rows[:50], "saved": not preview}
    if preview:
        db.rollback()
    else:
        audit(db, org, person.email, me, "import.done", what, created=created, existing=existing, skipped=len(skipped))
        db.commit()
    return result
