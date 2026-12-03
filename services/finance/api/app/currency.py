"""Amounts in other currencies.

The books are kept in the business's currency. An invoice or bill in another currency keeps its own amounts and the
rate of its date (the business's currency for one unit); posting converts each line at that rate. A payment is converted
at its own day's rate: what it clears off the receivable (or payable) is at the document's rate, and the difference is
an exchange gain or loss (realised). At a month's end, what is still open can be revalued at that day's rate
(unrealised), reversed the next day.
"""

import uuid
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Business, ExchangeRate
from .service import problem

CURRENCIES = ("RWF", "USD", "EUR", "GBP", "KES", "UGX", "TZS", "BIF", "CDF", "ZAR", "AED", "CNY", "INR", "XAF", "XOF", "ETB", "NGN", "GHS")


def conv(amount: int, rate) -> int:
    """An amount in another currency, in the business's (whole units, half up)."""
    return int((Decimal(amount) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def base_of(db: Session, org_id: uuid.UUID) -> str:
    return db.get(Business, org_id).currency


def rate_on(db: Session, org_id: uuid.UUID, currency: str, day: date) -> Decimal:
    """The latest rate on or before the day (1 for the business's own currency)."""
    if currency == base_of(db, org_id):
        return Decimal(1)
    r = db.scalar(select(ExchangeRate).where(ExchangeRate.org_id == org_id, ExchangeRate.currency == currency, ExchangeRate.day <= day)
                  .order_by(ExchangeRate.day.desc()).limit(1))
    if r is None:
        raise problem(409, "no_rate", "currency", currency=currency, day=day.isoformat())
    return Decimal(r.rate)


def base_total(doc) -> int:
    return doc.base_total if doc.base_total is not None else doc.total
