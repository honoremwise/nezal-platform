"""/api/customers: regular customers, buying on account, and paying what they owe.

- What a customer owes = sales paid "on account" - their payments - returns refunded to the account.
  A negative balance is money the shop owes them (store credit), usable on the next purchase.
- They can buy on account up to their credit limit (0 = not allowed). Owners and administrators
  set the limit; any cashier can add a customer at the till.
- Payments are kept as made; cash goes into the open shift of the person who took it.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import Integer, String, cast, func, literal_column, null, or_, select, text, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import CreditNote, Customer, CustomerPayment, Sale, SalePayment, Shift
from .api import _clean, problem, tenant_db

router = APIRouter(prefix="/api/customers")

Money = Annotated[int, Field(ge=0, le=10_000_000_000)]


def phone_digits(value: str | None) -> str | None:
    digits = "".join(ch for ch in (value or "") if ch.isdigit() or ch == "+")
    return digits or None


# ---------- balances ----------

def _on_account(org_id):
    return (select(Sale.customer_id.label("customer_id"), SalePayment.amount.label("amount"))
            .join(Sale, Sale.id == SalePayment.sale_id)
            .where(Sale.org_id == org_id, SalePayment.method == "account", Sale.customer_id.is_not(None)))


def _paid(org_id):
    return select(CustomerPayment.customer_id, -CustomerPayment.amount).where(CustomerPayment.org_id == org_id)


def _refunded(org_id):
    return (select(Sale.customer_id, -CreditNote.total).join(Sale, Sale.id == CreditNote.sale_id)
            .where(CreditNote.org_id == org_id, CreditNote.status == "approved", CreditNote.refund_method == "account"))


def balances_query(org_id):
    parts = union_all(_on_account(org_id), _paid(org_id), _refunded(org_id)).subquery()
    return select(parts.c.customer_id, func.sum(parts.c.amount).label("balance")).group_by(parts.c.customer_id)


def balance(db: Session, customer_id: uuid.UUID, org_id: uuid.UUID) -> int:
    q = balances_query(org_id).subquery()
    return int(db.scalar(select(q.c.balance).where(q.c.customer_id == customer_id)) or 0)


def lock_customer(db: Session, customer_id: uuid.UUID) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"customer:{customer_id}"})


def customer_out(c: Customer, owed: int = 0) -> dict:
    return {
        "id": str(c.id), "name": c.name, "phone": c.phone, "tin": c.tin, "address": c.address,
        "credit_limit": c.credit_limit, "note": c.note, "is_active": c.is_active, "balance": owed,
        "available": max(0, c.credit_limit - owed) if c.credit_limit else 0,
    }


def get_customer(db: Session, person: Person, customer_id: uuid.UUID) -> Customer:
    customer = db.scalar(select(Customer).where(Customer.id == customer_id, Customer.org_id == person.org_id))
    if customer is None:
        raise problem(404, "not_found", "customer_id")
    return customer


# ---------- customers ----------

class CustomerIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    tin: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=200)
    credit_limit: Money = 0
    note: str | None = Field(default=None, max_length=300)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _check(db: Session, person: Person, data: CustomerIn, exclude: uuid.UUID | None = None) -> None:
    phone = phone_digits(data.phone)
    if phone:
        query = select(Customer.id).where(Customer.org_id == person.org_id, Customer.phone == phone)
        if exclude is not None:
            query = query.where(Customer.id != exclude)
        if db.scalar(query) is not None:
            raise problem(409, "phone_taken", "phone")
    tin = _clean(data.tin)
    if tin and not (tin.isdigit() and len(tin) == 9):
        raise problem(422, "tin_format", "tin")


@router.get("")
def list_customers(q: str = "", owing: bool = False, limit: int = Query(200, ge=1, le=1000),
                   person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    owed = balances_query(person.org_id).subquery()
    query = (select(Customer, func.coalesce(owed.c.balance, 0))
             .outerjoin(owed, owed.c.customer_id == Customer.id).where(Customer.org_id == person.org_id))
    if q.strip():
        like = f"%{q.strip().lower()}%"
        digits = phone_digits(q)
        conditions = [func.lower(Customer.name).like(like)]
        if digits:
            conditions.append(Customer.phone.like(f"%{digits}%"))
        query = query.where(or_(*conditions))
    if owing:
        query = query.where(owed.c.balance > 0).order_by(owed.c.balance.desc())
    else:
        query = query.order_by(Customer.name)
    return [customer_out(c, int(b)) for c, b in db.execute(query.limit(limit))]


@router.get("/summary")
def summary(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    owed = balances_query(person.org_id).subquery()
    count, total = db.execute(select(func.count(), func.coalesce(func.sum(owed.c.balance), 0))
                              .where(owed.c.balance > 0)).one()
    return {"customers_owing": int(count), "total_owed": int(total)}


@router.post("", status_code=201)
def create_customer(data: CustomerIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _check(db, person, data)
    customer = Customer(org_id=person.org_id, name=data.name, phone=phone_digits(data.phone), tin=_clean(data.tin),
                        address=_clean(data.address), note=_clean(data.note), is_active=data.is_active,
                        # Only owners and administrators decide who may buy on account.
                        credit_limit=data.credit_limit if person.can_manage else 0)
    db.add(customer)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "phone_taken", "phone")
    return customer_out(customer)


@router.patch("/{customer_id}")
def update_customer(customer_id: uuid.UUID, data: CustomerIn, person: Person = Depends(manager),
                    db: Session = Depends(tenant_db)):
    customer = get_customer(db, person, customer_id)
    _check(db, person, data, exclude=customer.id)
    customer.name, customer.phone, customer.tin = data.name, phone_digits(data.phone), _clean(data.tin)
    customer.address, customer.note, customer.is_active = _clean(data.address), _clean(data.note), data.is_active
    customer.credit_limit = data.credit_limit
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "phone_taken", "phone")
    return customer_out(customer, balance(db, customer.id, person.org_id))


@router.get("/{customer_id}")
def statement(customer_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The customer with every sale on account, payment and refund to the account, oldest first,
    with the running balance."""
    customer = get_customer(db, person, customer_id)
    org = person.org_id
    sales = (select(literal_column("'sale'").label("kind"), Sale.id.label("ref_id"), Sale.seq.label("seq"),
                    Sale.created_at.label("at"), SalePayment.amount.label("amount"), Sale.user_name.label("who"),
                    cast(null(), String).label("method"))
             .join(Sale, Sale.id == SalePayment.sale_id)
             .where(Sale.org_id == org, Sale.customer_id == customer.id, SalePayment.method == "account"))
    payments = (select(literal_column("'payment'"), CustomerPayment.id, cast(null(), Integer), CustomerPayment.created_at,
                       -CustomerPayment.amount, CustomerPayment.user_name, CustomerPayment.method)
                .where(CustomerPayment.org_id == org, CustomerPayment.customer_id == customer.id))
    refunds = (select(literal_column("'refund'"), CreditNote.sale_id, CreditNote.seq, CreditNote.decided_at,
                      -CreditNote.total, CreditNote.decided_by_name, cast(null(), String))
               .join(Sale, Sale.id == CreditNote.sale_id)
               .where(CreditNote.org_id == org, Sale.customer_id == customer.id, CreditNote.status == "approved",
                      CreditNote.refund_method == "account"))
    rows = db.execute(union_all(sales, payments, refunds).order_by(text("at"), text("kind"))).all()
    running, entries = 0, []
    for kind, ref_id, seq, at, amount, by, method in rows:
        running += int(amount)
        number = None
        if seq is not None:
            number = f"{seq:06d}" if kind == "sale" else f"CN-{seq:06d}"
        entries.append({"kind": kind, "id": str(ref_id), "number": number, "at": at.isoformat(),
                        "amount": int(amount), "by": by, "method": method, "balance": running})
    return {**customer_out(customer, running), "entries": entries[-500:]}


# ---------- paying what they owe ----------

class PaymentIn(BaseModel):
    id: uuid.UUID  # made by the screen: sending twice records it once
    branch_id: uuid.UUID
    method: Literal["cash", "momo", "card"]
    amount: Annotated[int, Field(gt=0, le=10_000_000_000)]
    reference: str | None = Field(default=None, max_length=60)
    note: str | None = Field(default=None, max_length=300)


def _payment_out(p: CustomerPayment) -> dict:
    return {"id": str(p.id), "customer_id": str(p.customer_id), "branch": p.branch.name, "method": p.method,
            "amount": p.amount, "reference": p.reference, "note": p.note, "user_name": p.user_name,
            "created_at": p.created_at.isoformat()}


@router.post("/{customer_id}/payments", status_code=201)
def pay(customer_id: uuid.UUID, data: PaymentIn, response: Response, person: Person = Depends(current_person),
        db: Session = Depends(tenant_db)):
    from .stock import _branch

    existing = db.scalar(select(CustomerPayment).where(CustomerPayment.id == data.id,
                                                       CustomerPayment.org_id == person.org_id))
    if existing is not None:
        response.status_code = 200
        return {**_payment_out(existing), "balance": balance(db, existing.customer_id, person.org_id)}
    customer = get_customer(db, person, customer_id)
    _branch(db, person, data.branch_id, active=True)
    lock_customer(db, customer.id)
    owed = balance(db, customer.id, person.org_id)
    if data.amount > owed:
        raise problem(409, "more_than_owed", "amount")
    shift_id = None
    if data.method == "cash":
        shift = db.scalar(select(Shift).where(Shift.org_id == person.org_id, Shift.branch_id == data.branch_id,
                                              Shift.user_id == person.user_id, Shift.closed_at.is_(None)))
        if shift is None:
            raise problem(409, "no_open_shift")
        shift_id = shift.id
    payment = CustomerPayment(id=data.id, org_id=person.org_id, customer_id=customer.id, branch_id=data.branch_id,
                              shift_id=shift_id, method=data.method, amount=data.amount,
                              reference=_clean(data.reference), note=_clean(data.note), user_id=person.user_id,
                              user_name=person.name[:120] or person.email[:120])
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return {**_payment_out(payment), "balance": owed - data.amount}


def payments_between(db: Session, person: Person, since: datetime, until: datetime, branch_id: uuid.UUID | None):
    """Debt payments by method, for the payments report."""
    query = (select(CustomerPayment.method, func.count(CustomerPayment.id), func.sum(CustomerPayment.amount))
             .where(CustomerPayment.org_id == person.org_id, CustomerPayment.created_at >= since,
                    CustomerPayment.created_at < until))
    if branch_id is not None:
        query = query.where(CustomerPayment.branch_id == branch_id)
    return {m: (int(n), int(a)) for m, n, a in db.execute(query.group_by(CustomerPayment.method))}
