"""Exchange rates, and revaluing what is still open in other currencies at a month's end (unrealised gains and losses,
reversed the next day so the payment later books the real, realised difference)."""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..currency import CURRENCIES, base_total, conv, rate_on
from ..models import Bill, Business, ExchangeRate, Invoice, Journal
from ..service import audit, by_key, post, problem, reverse
from ..stock import keyed
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


def rate_out(r: ExchangeRate) -> dict:
    return {"id": str(r.id), "currency": r.currency, "day": r.day.isoformat(), "rate": float(r.rate)}


@router.get("/currencies")
def currencies(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The business's currency, the ones it can use, each one's latest rate and its history (newest first)."""
    b = db.get(Business, person.org_id)
    rows = db.scalars(select(ExchangeRate).where(ExchangeRate.org_id == person.org_id)
                      .order_by(ExchangeRate.currency, ExchangeRate.day.desc())).all()
    latest = {}
    for r in rows:
        latest.setdefault(r.currency, rate_out(r))
    return {"base": b.currency, "available": [c for c in CURRENCIES if c != b.currency], "latest": list(latest.values()),
            "rates": [rate_out(r) for r in rows[:500]]}


class RateIn(BaseModel):
    currency: str = Field(min_length=3, max_length=3)
    day: date
    rate: float = Field(gt=0, le=10**9)


@router.post("/currencies/rates", status_code=201)
def set_rate(data: RateIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A rate from a day (one per currency and day: saved again, it is replaced)."""
    from decimal import Decimal

    currency = data.currency.upper()
    b = db.get(Business, person.org_id)
    if currency == b.currency or currency not in CURRENCIES:
        raise problem(422, "invalid", "currency")
    r = db.scalar(select(ExchangeRate).where(ExchangeRate.org_id == person.org_id, ExchangeRate.currency == currency,
                                             ExchangeRate.day == data.day))
    if r is None:
        r = ExchangeRate(org_id=person.org_id, currency=currency, day=data.day, created_by=who(person))
        db.add(r)
    r.rate = Decimal(str(data.rate)).quantize(Decimal("0.000001"))
    audit(db, person.org_id, person.email, who(person), "rate.saved", f"{currency} {data.day.isoformat()}", rate=data.rate)
    db.commit()
    return rate_out(r)


@router.delete("/currencies/rates/{rate_id}", status_code=204)
def remove_rate(rate_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    r = db.get(ExchangeRate, rate_id)
    if r is None or r.org_id != person.org_id:
        raise problem(404, "not_found")
    db.delete(r)
    db.commit()
    return Response(status_code=204)


def _open_foreign(db: Session, org_id: uuid.UUID, until: date):
    for model in (Invoice, Bill):
        yield from db.scalars(select(model).where(model.org_id == org_id, model.status == "open", model.currency.is_not(None),
                                                  model.date <= until))


def unrealised_pending(db: Session, org_id: uuid.UUID, until: date) -> int:
    """How many open documents in other currencies are worth something else at the month's end than in the books, and
    are not revalued yet (no rate for that day counts too)."""
    if db.scalar(select(Journal.id).where(Journal.org_id == org_id, Journal.external_key == f"fx-reval:{until.isoformat()}")):
        return 0
    n = 0
    for d in _open_foreign(db, org_id, until):
        try:
            now = conv(d.total - d.paid, rate_on(db, org_id, d.currency, until))
        except Exception:  # no rate yet
            n += 1
            continue
        n += now != base_total(d) - (d.base_paid or 0)
    return n


class RevalueIn(BaseModel):
    day: date


@router.post("/currencies/revalue")
def revalue(data: RevalueIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """What is still owed in other currencies, at the day's rate: the difference with the books is an unrealised gain or
    loss, booked on the day and reversed the next day. Once per day."""
    key = f"fx-reval:{data.day.isoformat()}"
    if db.scalar(select(Journal.id).where(Journal.org_id == person.org_id, Journal.external_key == key)):
        raise problem(409, "already_revalued")
    fx = keyed(db, person.org_id, "fx", "Exchange gains and losses", "income", "other_income")
    receivable, payable = by_key(db, person.org_id, "receivable"), by_key(db, person.org_id, "payable")
    lines, rows = [], []
    for d in _open_foreign(db, person.org_id, data.day):
        left = d.total - d.paid
        carried = base_total(d) - (d.base_paid or 0)
        now = conv(left, rate_on(db, person.org_id, d.currency, data.day))
        diff = now - carried
        if not diff:
            continue
        selling = isinstance(d, Invoice)
        name = f"{'Invoice' if selling else 'Bill'} {d.number} · {d.contact.name} ({left:,} {d.currency})"
        rows.append({"document": name, "difference": diff if selling else -diff})
        if selling:  # owed to us is worth more (gain) or less (loss)
            lines += ([{"account": receivable, "debit": diff, "description": name}, {"account": fx, "credit": diff}] if diff > 0
                      else [{"account": fx, "debit": -diff}, {"account": receivable, "credit": -diff, "description": name}])
        else:  # what we owe grew (loss) or shrank (gain)
            lines += ([{"account": fx, "debit": diff}, {"account": payable, "credit": diff, "description": name}] if diff > 0
                      else [{"account": payable, "debit": -diff, "description": name}, {"account": fx, "credit": -diff}])
    journal = None
    if lines:
        journal = post(db, person.org_id, data.day, f"Revaluation of foreign currency amounts at {data.day:%d %b %Y}", lines,
                       who(person), "manual", external_key=key)
        reverse(db, journal, data.day + timedelta(days=1), who(person), f"Reversal: revaluation at {data.day:%d %b %Y}")
        audit(db, person.org_id, person.email, who(person), "fx.revalued", data.day.isoformat(), total=sum(r["difference"] for r in rows))
    db.commit()
    return {"day": data.day.isoformat(), "documents": rows, "total": sum(r["difference"] for r in rows),
            "journal_id": str(journal.id) if journal else None}


@router.get("/currencies/open")
def open_amounts(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """What is still owed in other currencies: by currency, to receive and to pay, and what it is in the books."""
    out: dict[str, dict] = {}
    for d in _open_foreign(db, person.org_id, date.max):
        x = out.setdefault(d.currency, {"currency": d.currency, "to_receive": 0, "to_pay": 0, "in_books": 0})
        left = d.total - d.paid
        if isinstance(d, Invoice):
            x["to_receive"] += left
            x["in_books"] += base_total(d) - (d.base_paid or 0)
        else:
            x["to_pay"] += left
            x["in_books"] -= base_total(d) - (d.base_paid or 0)
    return list(out.values())
