"""Invoices (sales) and bills (purchases), and the payments for them.

A document is a draft while it is written (changed freely, nothing in the books); approving it posts it to the books
and it is open until paid; payments (one or more) bring what is still owed down to nothing; voiding reverses what it
posted (its payments first). An invoice can be sent to the customer by email, and downloaded as a PDF.
"""

import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify, stock
from ..currency import base_total, conv
from ..auth import Person, current_person
from ..models import Bill, BillLine, Business, Invoice, InvoiceLine, Item, Journal, Order, OrderLine, Payment, TaxRate, utcnow
from ..service import (
    account_of,
    audit,
    by_key,
    clean,
    contact_of,
    due_after,
    line_amount,
    money_account,
    open_period,
    post,
    post_bill,
    post_invoice,
    problem,
    reverse,
    settle,
    tax_on,
    today,
    totals,
)
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")
Kind = Literal["invoices", "bills"]
MODELS = {"invoices": (Invoice, InvoiceLine), "bills": (Bill, BillLine)}
MAX_LINES = 100


def doc_row(d: Invoice | Bill) -> dict:
    now = today()
    return {"id": str(d.id), "number": d.number, "date": d.date.isoformat(), "due_date": d.due_date.isoformat(),
            "status": d.status, "contact_id": str(d.contact_id), "contact": d.contact.name, "reference": d.reference,
            "subtotal": d.subtotal, "tax": d.tax, "total": d.total, "paid": d.paid, "due": d.total - d.paid if d.status == "open" else 0,
            "overdue": d.status == "open" and d.due_date < now, "days_late": max(0, (now - d.due_date).days) if d.status == "open" else 0,
            "sent_at": d.sent_at.isoformat() if isinstance(d, Invoice) and d.sent_at else None,
            "location_id": str(d.location_id) if d.location_id else None,
            "currency": d.currency, "rate": float(d.rate or 1), "base_total": base_total(d)}


def doc_out(db: Session, d: Invoice | Bill) -> dict:
    kind = "invoice" if isinstance(d, Invoice) else "bill"
    payments = db.scalars(select(Payment).where(getattr(Payment, f"{kind}_id") == d.id).order_by(Payment.date)).all()
    return {**doc_row(d), "kind": kind, "notes": d.notes, "created_by": d.created_by,
            "contact_email": d.contact.email, "contact_tin": d.contact.tin, "contact_address": d.contact.address,
            "lines": [{"id": str(x.id), "item_id": str(x.item_id) if x.item_id else None, "description": x.description,
                       "quantity": float(x.quantity), "unit_price": x.unit_price, "account_id": str(x.account_id),
                       "tax_rate_id": str(x.tax_rate_id) if x.tax_rate_id else None, "amount": x.amount, "tax": x.tax,
                       "order_line_id": str(x.order_line_id) if x.order_line_id else None}
                      for x in d.lines],
            "payments": [payment_out(p) for p in payments], "approval": _approval_of(db, d)}


def _approval_of(db: Session, d) -> dict | None:
    if not isinstance(d, Bill):
        return None
    from .approvals import approval_out, current

    a = current(db, d.org_id, "bill", d.id)
    return approval_out(a) if a is not None else None


def payment_out(p: Payment) -> dict:
    return {"id": str(p.id), "kind": p.kind, "date": p.date.isoformat(), "amount": p.amount, "method": p.method,
            "rate": float(p.rate or 1), "base_amount": p.base_amount if p.base_amount is not None else p.amount,
            "reference": p.reference, "account_id": str(p.account_id), "journal_id": str(p.journal_id) if p.journal_id else None}


def _doc(db: Session, person: Person, kind: Kind, doc_id: uuid.UUID, lock: bool = False) -> Invoice | Bill:
    model = MODELS[kind][0]
    q = select(model).where(model.id == doc_id, model.org_id == person.org_id)
    d = db.scalar(q.with_for_update() if lock else q)
    if d is None:
        raise problem(404, "not_found")
    return d


@router.get("/{kind}")
def documents(kind: Kind, status: Literal["all", "draft", "open", "overdue", "paid", "void"] = "all",
              contact_id: uuid.UUID | None = None, q: str = "", limit: int = Query(300, ge=1, le=2000),
              person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Invoices or bills, newest first, with how much is open and late overall."""
    model = MODELS[kind][0]
    query = select(model).where(model.org_id == person.org_id)
    if status == "overdue":
        query = query.where(model.status == "open", model.due_date < today())
    elif status != "all":
        query = query.where(model.status == status)
    if contact_id:
        query = query.where(model.contact_id == contact_id)
    if q.strip():
        text = q.strip()[:80]
        from ..models import Contact

        match = model.reference.ilike(f"%{text}%") | model.contact_id.in_(
            select(Contact.id).where(Contact.org_id == person.org_id, Contact.name.ilike(f"%{text}%")))
        query = query.where(match | (model.number == int(text)) if text.isdigit() else match)
    rows = [doc_row(d) for d in db.scalars(query.order_by(model.date.desc(), model.number.desc()).limit(limit))]
    every = db.execute(select(model.status, model.total, model.paid, model.due_date).where(model.org_id == person.org_id)).all()
    now = today()
    summary = {"draft": sum(t for s, t, _p, _d in every if s == "draft"),
               "open": sum(t - p for s, t, p, _d in every if s == "open"),
               "overdue": sum(t - p for s, t, p, d in every if s == "open" and d < now),
               "paid": sum(p for s, _t, p, _d in every if s in ("paid", "open"))}
    return {"documents": rows, "summary": summary}


class LineIn(BaseModel):
    item_id: uuid.UUID | None = None
    description: str = Field(default="", max_length=300)
    quantity: float = Field(default=1, gt=0, le=10**9)
    unit_price: int = Field(default=0, ge=0, le=10**13)
    account_id: uuid.UUID | None = None
    tax_rate_id: uuid.UUID | None = None
    order_line_id: uuid.UUID | None = None  # the order line it invoices or bills


class DocIn(BaseModel):
    contact_id: uuid.UUID
    date: date
    due_date: date | None = None  # empty: the contact's payment terms
    reference: str | None = Field(default=None, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)
    lines: list[LineIn] = Field(min_length=1, max_length=MAX_LINES)
    currency: str | None = Field(default=None, min_length=3, max_length=3)  # empty: the contact's, else the business's
    rate: float | None = Field(default=None, gt=0, le=10**9)  # empty: the rate of its date
    location_id: uuid.UUID | None = None  # stock leaves from (invoices) or arrives at (bills); empty: the default


def _fill(db: Session, person: Person, kind: Kind, d: Invoice | Bill, data: DocIn) -> None:
    """The document's lines, amounts and VAT worked out here (prices from the item when not given)."""
    model_line = MODELS[kind][1]
    selling = kind == "invoices"
    contact = contact_of(db, person.org_id, data.contact_id, "contact_id", "customer" if selling else "vendor")
    d.contact_id, d.contact, d.date = contact.id, contact, data.date
    d.due_date = data.due_date or due_after(data.date, contact.terms_days)
    if d.due_date < d.date:
        raise problem(422, "due_before_date", "due_date")
    d.reference, d.notes = clean(data.reference), clean(data.notes)
    business = db.get(Business, person.org_id)
    vat = business.vat_registered
    currency = (data.currency or contact.currency or business.currency).upper()
    if currency == business.currency:
        d.currency, d.rate = None, Decimal(1)
    else:
        from ..currency import CURRENCIES, rate_on

        if currency not in CURRENCIES:
            raise problem(422, "invalid", "currency")
        d.currency = currency
        d.rate = Decimal(str(data.rate)).quantize(Decimal("0.000001")) if data.rate else rate_on(db, person.org_id, currency, data.date)
    d.location_id = stock.location_of(db, person.org_id, data.location_id).id if data.location_id else None
    d.lines.clear()
    db.flush()
    for i, x in enumerate(data.lines):
        where = f"lines.{i}"
        item = db.get(Item, x.item_id) if x.item_id else None
        if x.item_id and (item is None or item.org_id != person.org_id):
            raise problem(422, "invalid", f"{where}.item_id")
        account_id = x.account_id or (item and (item.income_account_id if selling else item.expense_account_id))
        if account_id is None:
            account_id = by_key(db, person.org_id, "sales" if selling else "other_expense").id
        ordered = stock.order_line(db, person.org_id, x.order_line_id, ("quote", "sales_order") if selling else ("purchase_order",),
                                   f"{where}.order_line_id") if x.order_line_id else None
        if not selling and item is not None and item.track_stock:
            # Stock bought: into Stock, or (goods received on its purchase order) clearing "goods received, not billed".
            account_id = (stock.grni_account(db, person.org_id) if ordered and Decimal(ordered.received) > 0
                          else stock.stock_account(db, person.org_id)).id
        account_of(db, person.org_id, account_id, f"{where}.account_id",
                   types=("income",) if selling else ("expense", "asset", "liability", "equity"))
        rate_id = x.tax_rate_id if x.tax_rate_id else (item.tax_rate_id if item and x.tax_rate_id is None else None)
        rate = db.get(TaxRate, rate_id) if rate_id else None
        if rate_id and (rate is None or rate.org_id != person.org_id):
            raise problem(422, "invalid", f"{where}.tax_rate_id")
        price = x.unit_price or (item and ((item.sale_price if selling else item.purchase_price) or 0)) or 0
        description = clean(x.description) or (item.name if item else None)
        if not description:
            raise problem(422, "description_required", f"{where}.description")
        try:
            quantity = Decimal(str(x.quantity)).quantize(Decimal("0.001"))
        except InvalidOperation:
            raise problem(422, "invalid", f"{where}.quantity") from None
        amount = line_amount(quantity, price)
        d.lines.append(model_line(org_id=person.org_id, position=i, item_id=item.id if item else None, description=description[:300],
                                  quantity=quantity, unit_price=price, account_id=account_id, tax_rate_id=rate.id if rate else None,
                                  amount=amount, tax=tax_on(amount, rate) if vat else 0,
                                  order_line_id=ordered.id if ordered else None))
    totals(d)
    if d.total <= 0:
        raise problem(422, "total_zero", "lines")


@router.post("/{kind}", status_code=201)
def add_document(kind: Kind, data: DocIn, approve: bool = False, person: Person = Depends(bookkeeper),
                 db: Session = Depends(tenant_db)):
    """A new invoice or bill, a draft (or approved at once: approve=true)."""
    model = MODELS[kind][0]
    b = db.scalar(select(Business).where(Business.id == person.org_id).with_for_update())
    seq = "invoice_seq" if kind == "invoices" else "bill_seq"
    setattr(b, seq, getattr(b, seq) + 1)
    d = model(org_id=person.org_id, number=getattr(b, seq), status="draft", paid=0, created_by=who(person))
    db.add(d)
    _fill(db, person, kind, d, data)
    if approve:
        _approve(db, person, kind, d)
    db.commit()
    return doc_out(db, d)


@router.get("/{kind}/{doc_id}")
def document(kind: Kind, doc_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return doc_out(db, _doc(db, person, kind, doc_id))


@router.put("/{kind}/{doc_id}")
def edit_document(kind: Kind, doc_id: uuid.UUID, data: DocIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Only a draft changes; an approved document is voided and made again."""
    d = _doc(db, person, kind, doc_id, lock=True)
    if d.status != "draft":
        raise problem(409, "not_a_draft")
    _fill(db, person, kind, d, data)
    db.commit()
    return doc_out(db, d)


@router.delete("/{kind}/{doc_id}", status_code=204)
def delete_draft(kind: Kind, doc_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    d = _doc(db, person, kind, doc_id, lock=True)
    if d.status != "draft":
        raise problem(409, "not_a_draft")
    db.delete(d)
    db.commit()
    return Response(status_code=204)


def _stock_lines(db: Session, person: Person, kind: Kind, d: Invoice | Bill) -> list[dict]:
    """Stock in the same journal: the cost of products sold (invoices); products bought without receiving them on a
    purchase order go into stock, and a bill's price different from its order's adjusts their value (bills).
    Order lines count what is invoiced or billed."""
    me, extra = who(person), []
    touched: dict[uuid.UUID, object] = {}
    from ..models import Location

    loc = db.get(Location, d.location_id) if d.location_id else None
    for x in d.lines:
        ordered = db.get(OrderLine, x.order_line_id) if x.order_line_id else None
        item = stock.tracked(db, x.item_id)
        if kind == "invoices":
            if item is not None:
                cost = stock.take_out(db, item, Decimal(x.quantity), d.date, "sale", me, d.id, f"Invoice {d.number}", loc)
                extra += [{"account": stock.cogs_account(db, d.org_id), "debit": cost, "description": f"Cost of {x.description}"[:300]},
                          {"account": stock.stock_account(db, d.org_id), "credit": cost, "description": x.description}]
        elif item is not None:
            received = ordered is not None and Decimal(ordered.received) > 0  # as it is now, not when the draft was written
            x.account_id = (stock.grni_account(db, d.org_id) if received else stock.stock_account(db, d.org_id)).id
            in_books = conv(x.amount, d.rate or 1)  # stock is valued in the business's currency
            if received:
                rate = db.get(Order, ordered.order_id).rate or 1
                at_order = stock.money(Decimal(x.quantity) * Decimal(ordered.unit_price) * Decimal(rate))
                diff = in_books - at_order  # the bill's price against the order's: the goods' value changes by it
                if diff:
                    stock.move(db, item, d.date, "bill", Decimal(0), diff, me, d.id, f"Bill {d.number}: price differs from the order")
                    s_acc, g_acc = stock.stock_account(db, d.org_id), stock.grni_account(db, d.org_id)
                    extra += ([{"account": s_acc, "debit": diff}, {"account": g_acc, "credit": diff}] if diff > 0
                              else [{"account": g_acc, "debit": -diff}, {"account": s_acc, "credit": -diff}])
            else:
                stock.move(db, item, d.date, "bill", Decimal(x.quantity), in_books, me, d.id, f"Bill {d.number}", loc)
        if ordered is not None:
            ordered.invoiced = Decimal(ordered.invoiced) + Decimal(x.quantity)
            touched[ordered.order_id] = True
    for order_id in touched:
        stock.order_status(db.get(Order, order_id))
    return extra


def _approve(db: Session, person: Person, kind: Kind, d: Invoice | Bill) -> bool:
    """Posted; False when a bill waits for its approvers (it stays a draft)."""
    if d.status != "draft":
        raise problem(409, "not_a_draft")
    if kind == "bills":
        from .approvals import check_and_record

        if not check_and_record(db, person, "bill", d.id, d.total, f"Bill {d.number} · {d.contact.name}"):
            return False
    d.status = "open"
    extra = _stock_lines(db, person, kind, d)
    (post_invoice if kind == "invoices" else post_bill)(db, d, who(person), extra)
    if d.journal_id:
        stock.link(db, d.journal_id)
    audit(db, person.org_id, person.email, who(person), f"{kind[:-1]}.approved", f"{kind[:-1].title()} {d.number} · {d.contact.name}",
          total=d.total, currency=d.currency, ref=f"/api/{kind}/{d.id}", id=str(d.id), number=d.number)
    return True


@router.post("/{kind}/{doc_id}/approve")
def approve(kind: Kind, doc_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Posted to the books: the receivable (or payable), income (or costs) and VAT."""
    d = _doc(db, person, kind, doc_id, lock=True)
    if not _approve(db, person, kind, d):
        from .approvals import current, waiting_response

        db.commit()
        return waiting_response(current(db, person.org_id, "bill", d.id), person)
    db.commit()
    return doc_out(db, d)


class VoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/{kind}/{doc_id}/void")
def void(kind: Kind, doc_id: uuid.UUID, data: VoidIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Cancelled: its payments and its posting are reversed in the books, dated today; it stays, marked void."""
    d = _doc(db, person, kind, doc_id, lock=True)
    if d.status in ("draft", "void"):
        raise problem(409, "not_posted")
    day = today()
    pay_field = Payment.invoice_id if kind == "invoices" else Payment.bill_id
    for p in db.scalars(select(Payment).where(pay_field == d.id)):
        if p.journal_id:
            reverse(db, db.get(Journal, p.journal_id), day, who(person), f"Void payment of {kind[:-1]} {d.number}: {data.reason}")
    if d.journal_id:
        reverse(db, db.get(Journal, d.journal_id), day, who(person), f"Void {kind[:-1]} {d.number}: {data.reason}")
    stock.undo(db, d.id, day, who(person), f"Void {kind[:-1]} {d.number}")
    touched = set()
    for x in d.lines:
        ordered = db.get(OrderLine, x.order_line_id) if x.order_line_id else None
        if ordered is not None:
            ordered.invoiced = max(Decimal(0), Decimal(ordered.invoiced) - Decimal(x.quantity))
            touched.add(ordered.order_id)
    for order_id in touched:
        stock.order_status(db.get(Order, order_id))
    d.status, d.paid, d.base_paid = "void", 0, 0
    audit(db, person.org_id, person.email, who(person), f"{kind[:-1]}.voided", f"{kind[:-1].title()} {d.number} · {d.contact.name}",
          total=d.total, reason=data.reason, ref=f"/api/{kind}/{d.id}", id=str(d.id), number=d.number)
    db.commit()
    return doc_out(db, d)


class PayIn(BaseModel):
    date: date
    amount: int = Field(gt=0, le=10**14)
    account_id: uuid.UUID  # the bank, mobile money or cash account the money went in or out of
    method: Literal["bank", "momo", "cash", "cheque", "card"] = "bank"
    reference: str | None = Field(default=None, max_length=80)
    rate: float | None = Field(default=None, gt=0, le=10**9)  # another currency: the day's rate (empty: the rate of that day)


@router.post("/{kind}/{doc_id}/payments", status_code=201)
def pay(kind: Kind, doc_id: uuid.UUID, data: PayIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Money received for an invoice, or paid for a bill: at most what is still owed."""
    d = _doc(db, person, kind, doc_id, lock=True)
    if d.status != "open":
        raise problem(409, "not_open")
    if data.amount > d.total - d.paid:
        raise problem(422, "more_than_due", "amount", due=d.total - d.paid)
    if data.date < d.date:
        raise problem(422, "paid_before_date", "date")
    bank = money_account(db, person.org_id, data.account_id, "account_id")
    selling = kind == "invoices"
    if not selling:
        from .approvals import check_and_record, waiting_response

        label = f"Pay bill {d.number} · {d.contact.name}: {data.amount:,}"
        if not check_and_record(db, person, "bill_payment", None, data.amount, label,
                                {"bill_id": str(d.id), "data": data.model_dump(mode="json")}):
            from ..models import Approval

            a = db.scalar(select(Approval).where(Approval.org_id == person.org_id, Approval.kind == "bill_payment")
                          .order_by(Approval.created_at.desc()).limit(1))
            db.commit()
            return waiting_response(a, person)
    # Another currency: the bank moves at the day's rate; the receivable (or payable) clears at the document's; the
    # difference is an exchange gain or loss. The last payment clears all that is left (no rounding crumbs).
    if d.currency:
        from ..currency import rate_on

        rate = Decimal(str(data.rate)).quantize(Decimal("0.000001")) if data.rate else rate_on(db, person.org_id, d.currency, data.date)
    else:
        rate = Decimal(1)
    in_bank = conv(data.amount, rate)
    left = base_total(d) - (d.base_paid or 0)
    cleared = left if data.amount == d.total - d.paid else min(conv(data.amount, d.rate or 1), left)
    p = Payment(org_id=person.org_id, kind="received" if selling else "made", date=data.date, contact_id=d.contact_id,
                invoice_id=d.id if selling else None, bill_id=None if selling else d.id, account_id=bank.id, amount=data.amount,
                method=data.method, reference=clean(data.reference), created_by=who(person), rate=rate, base_amount=in_bank,
                cleared=cleared)
    db.add(p)
    db.flush()
    other = by_key(db, person.org_id, "receivable" if selling else "payable")
    label = f"{'Payment for invoice' if selling else 'Payment of bill'} {d.number} · {d.contact.name}"
    lines = ([{"account": bank, "debit": in_bank}, {"account": other, "credit": cleared}] if selling
             else [{"account": other, "debit": cleared}, {"account": bank, "credit": in_bank}])
    gain = (in_bank - cleared) if selling else (cleared - in_bank)
    if gain:
        fx = stock.keyed(db, person.org_id, "fx", "Exchange gains and losses", "income", "other_income")
        lines.append({"account": fx, "credit": gain, "description": "Exchange gain"} if gain > 0
                     else {"account": fx, "debit": -gain, "description": "Exchange loss"})
    j = post(db, person.org_id, p.date, label + (f" ({p.reference})" if p.reference else ""), lines, who(person), "payment", p.id, d.contact_id)
    p.journal_id = j.id
    d.paid += p.amount
    d.base_paid = (d.base_paid or 0) + cleared
    settle(d)
    audit(db, person.org_id, person.email, who(person), "payment.received" if selling else "payment.made", label, amount=p.amount,
          reference=p.reference, ref=f"/api/{kind}/{d.id}", id=str(d.id), number=d.number, payment_id=str(p.id), still_owed=d.total - d.paid)
    db.commit()
    return doc_out(db, d)


@router.delete("/{kind}/{doc_id}/payments/{payment_id}")
def undo_payment(kind: Kind, doc_id: uuid.UUID, payment_id: uuid.UUID, person: Person = Depends(bookkeeper),
                 db: Session = Depends(tenant_db)):
    """A payment recorded by mistake: reversed in the books, and the document owed again."""
    d = _doc(db, person, kind, doc_id, lock=True)
    p = db.get(Payment, payment_id)
    if p is None or p.org_id != person.org_id or (p.invoice_id or p.bill_id) != d.id:
        raise problem(404, "not_found")
    open_period(db, person.org_id, p.date)
    if p.journal_id:
        reverse(db, db.get(Journal, p.journal_id), today(), who(person), f"Undo payment of {kind[:-1]} {d.number}")
    d.paid -= p.amount
    d.base_paid = (d.base_paid or 0) - (p.cleared if p.cleared is not None else p.amount)
    db.delete(p)
    if d.status == "paid":
        d.status = "open"
    settle(d)
    audit(db, person.org_id, person.email, who(person), "payment.undone", f"{kind[:-1].title()} {d.number}", amount=p.amount,
          ref=f"/api/{kind}/{d.id}", id=str(d.id))
    db.commit()
    return doc_out(db, d)


# ---------- sending and printing invoices ----------

def money(n: int, currency: str) -> str:
    return f"{n:,} {currency}"


@router.post("/invoices/{doc_id}/send")
def send_invoice(doc_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """The invoice by email to the customer, with a link-free summary and the PDF (approved invoices only)."""
    d = _doc(db, person, "invoices", doc_id)
    if d.status not in ("open", "paid"):
        raise problem(409, "approve_first")
    if not d.contact.email:
        raise problem(422, "contact_has_no_email")
    b = db.get(Business, person.org_id)
    lines = "\n".join(f"- {x.description}: {money(x.amount + x.tax, (d.currency or b.currency))}" for x in d.lines)
    body = (f"Hello {d.contact.name},\n\nPlease find invoice {d.number} from {b.name}, dated {d.date:%d %b %Y}.\n\n{lines}\n\n"
            f"Total: {money(d.total, (d.currency or b.currency))}\nStill to pay: {money(d.total - d.paid, (d.currency or b.currency))} by {d.due_date:%d %b %Y}\n"
            + (f"\n{b.invoice_note}\n" if b.invoice_note else ""))
    notify.queue(db, person.org_id, d.contact.email, f"Invoice {d.number} from {b.name}", body, "invoice_sent",
                 f"invoice:{d.id}:{utcnow().timestamp():.0f}", attachments=[(f"invoice-{d.number}.pdf", invoice_pdf(b, d), "application/pdf")],
                 reply_to=b.email)
    d.sent_at = utcnow()
    audit(db, person.org_id, person.email, who(person), "invoice.sent", f"Invoice {d.number} · {d.contact.name}", to=d.contact.email, ref=f"/api/invoices/{d.id}", id=str(d.id))
    db.commit()
    return doc_out(db, d)


def invoice_pdf(b: Business, d, title: str = "INVOICE", due_label: str = "Due") -> bytes:
    """An invoice, or a quote or order (title and the due date's label change; no payments on those)."""
    import io

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    w, h = A4
    blue = colors.HexColor("#0063cf")
    c.setFillColor(blue)
    c.rect(0, h - 8 * mm, w, 8 * mm, stroke=0, fill=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(20 * mm, h - 25 * mm, b.name)
    c.setFont("Helvetica", 9)
    y = h - 31 * mm
    for text in (b.address, f"TIN {b.tin}" if b.tin else None, b.phone, b.email):
        if text:
            c.drawString(20 * mm, y, text[:90])
            y -= 4.5 * mm
    c.setFont("Helvetica-Bold", 22)
    c.setFillColor(blue)
    c.drawRightString(w - 20 * mm, h - 25 * mm, title)
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 9.5)
    right = [("Number", str(d.number)), ("Date", f"{d.date:%d %b %Y}")] + ([(due_label, f"{d.due_date:%d %b %Y}")] if d.due_date else [])
    if d.reference:
        right.append(("Reference", d.reference))
    ry = h - 32 * mm
    for label, value in right:
        c.drawRightString(w - 45 * mm, ry, label)
        c.drawRightString(w - 20 * mm, ry, value)
        ry -= 5 * mm
    y = min(y, ry) - 8 * mm
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(20 * mm, y, "Bill to")
    c.setFont("Helvetica", 9.5)
    y -= 5 * mm
    for text in (d.contact.name, d.contact.address, f"TIN {d.contact.tin}" if d.contact.tin else None, d.contact.email):
        if text:
            c.drawString(20 * mm, y, text[:90])
            y -= 4.5 * mm
    y -= 6 * mm
    cols = [(20, "Description", "l"), (120, "Qty", "r"), (145, "Price", "r"), (165, "VAT", "r"), (190, "Amount", "r")]
    c.setFillColor(colors.HexColor("#eef2fb"))
    c.rect(18 * mm, y - 2 * mm, w - 36 * mm, 7 * mm, stroke=0, fill=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 9)
    for x, label, align in cols:
        (c.drawString if align == "l" else c.drawRightString)(x * mm, y, label)
    c.setFont("Helvetica", 9)
    y -= 7 * mm
    for line in d.lines:
        if y < 40 * mm:
            c.showPage()
            y = h - 25 * mm
            c.setFont("Helvetica", 9)
        q = f"{float(line.quantity):g}"
        c.drawString(20 * mm, y, line.description[:60])
        c.drawRightString(120 * mm, y, q)
        c.drawRightString(145 * mm, y, f"{line.unit_price:,}")
        c.drawRightString(165 * mm, y, f"{line.tax:,}")
        c.drawRightString(190 * mm, y, f"{line.amount:,}")
        y -= 6 * mm
    c.line(120 * mm, y + 2 * mm, 190 * mm, y + 2 * mm)
    paid = getattr(d, "paid", None)
    rows = [("Subtotal", d.subtotal, False), ("VAT", d.tax, False), ("Total", d.total, True)]
    if paid is not None:
        rows += [("Paid", paid, False), ("To pay", d.total - paid if d.status == "open" else 0, True)]
    for label, value, bold in rows:
        y -= 5.5 * mm
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10 if bold else 9)
        c.drawRightString(165 * mm, y, label)
        c.drawRightString(190 * mm, y, money(value, (getattr(d, "currency", None) or b.currency)))
    if b.invoice_note or d.notes:
        y -= 12 * mm
        c.setFont("Helvetica", 8.5)
        for text in ((d.notes or "") + "\n" + (b.invoice_note or "")).strip().splitlines():
            c.drawString(20 * mm, y, text[:110])
            y -= 4.2 * mm
    c.setFont("Helvetica", 7.5)
    c.setFillColor(colors.grey)
    c.drawString(20 * mm, 12 * mm, f"{b.name} · made with Nezal Finance")
    c.showPage()
    c.save()
    return out.getvalue()


@router.get("/invoices/{doc_id}/invoice.pdf")
def download_invoice(doc_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    d = _doc(db, person, "invoices", doc_id)
    pdf = invoice_pdf(db.get(Business, person.org_id), d)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="invoice-{d.number}.pdf"'})
