"""/api/dashboard: the owner's view of the business today, for one branch or all of them.

Sales are counted on the day they were made, refunds on the day they were approved (Kigali time).
Profit is before VAT, from the last purchase cost; lines without a known cost are left out
(and the answer says so).
"""

import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import (
    Branch,
    CreditNote,
    CreditNoteLine,
    Delivery,
    HeldBasket,
    Product,
    Sale,
    SaleLine,
    SalePayment,
    Shift,
    StockMovement,
)
from ..pricing import TIMEZONE, today, whole
from .api import tenant_db
from .customers import balances_query

router = APIRouter(prefix="/api")

DAY = func.date(func.timezone("Africa/Kigali", Sale.created_at))


def _start(day) -> datetime:
    return datetime.combine(day, time(0), tzinfo=TIMEZONE)


@router.get("/dashboard")
def dashboard(branch_id: uuid.UUID | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    org = person.org_id
    on = today()
    day_start, tomorrow = _start(on), _start(on + timedelta(days=1))
    month_start = _start(on.replace(day=1))
    series_start = _start(on - timedelta(days=29))

    def sales(query):
        query = query.where(Sale.org_id == org)
        return query.where(Sale.branch_id == branch_id) if branch_id else query

    def notes(query):
        query = query.where(CreditNote.org_id == org, CreditNote.status == "approved")
        return query.where(CreditNote.branch_id == branch_id) if branch_id else query

    def totals(since, until) -> dict:
        n, total = db.execute(sales(select(func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0))
                                    .where(Sale.created_at >= since, Sale.created_at < until))).one()
        refunds = db.scalar(notes(select(func.coalesce(func.sum(CreditNote.total), 0))
                                  .where(CreditNote.decided_at >= since, CreditNote.decided_at < until)))
        return {"receipts": int(n), "sales": int(total), "refunds": int(refunds), "net": int(total) - int(refunds)}

    # Every day of the last 30, including days without sales.
    by_day = dict(db.execute(sales(select(DAY, func.sum(Sale.total)).where(Sale.created_at >= series_start))
                             .group_by(DAY)).all())
    series = [{"day": d.isoformat(), "sales": int(by_day.get(d, 0))}
              for d in (on - timedelta(days=29 - i) for i in range(30))]

    # Profit this month (before VAT), net of approved returns.
    known = SaleLine.unit_cost.is_not(None)
    profit, unknown = db.execute(sales(
        select(func.coalesce(func.sum(case((known, SaleLine.total - SaleLine.vat - SaleLine.quantity * SaleLine.unit_cost),
                                           else_=0)), 0),
               func.coalesce(func.sum(case((known, 0), else_=1)), 0))
        .join(Sale, Sale.id == SaleLine.sale_id).where(Sale.created_at >= month_start))).one()
    back_known = CreditNoteLine.unit_cost.is_not(None)
    profit_back = db.scalar(notes(
        select(func.coalesce(func.sum(case((back_known, CreditNoteLine.amount - CreditNoteLine.vat
                                            - CreditNoteLine.quantity * CreditNoteLine.unit_cost), else_=0)), 0))
        .join(CreditNote, CreditNote.id == CreditNoteLine.credit_note_id).where(CreditNote.decided_at >= month_start)))

    top = db.execute(sales(
        select(SaleLine.product_id, func.max(SaleLine.name), func.max(SaleLine.unit), func.sum(SaleLine.quantity),
               func.sum(SaleLine.total))
        .join(Sale, Sale.id == SaleLine.sale_id).where(Sale.created_at >= month_start))
        .group_by(SaleLine.product_id).order_by(func.sum(SaleLine.total).desc()).limit(5)).all()

    methods = db.execute(sales(select(SalePayment.method, func.sum(SalePayment.amount))
                               .join(Sale, Sale.id == SalePayment.sale_id)
                               .where(Sale.created_at >= day_start, Sale.created_at < tomorrow))
                         .group_by(SalePayment.method)).all()
    change = db.scalar(sales(select(func.coalesce(func.sum(Sale.change), 0))
                             .where(Sale.created_at >= day_start, Sale.created_at < tomorrow)))

    shift_query = select(Shift).where(Shift.org_id == org, Shift.closed_at.is_(None))
    if branch_id:
        shift_query = shift_query.where(Shift.branch_id == branch_id)
    open_shifts = []
    for shift in db.scalars(shift_query.order_by(Shift.opened_at)):
        n, total = db.execute(select(func.count(Sale.id), func.coalesce(func.sum(Sale.total), 0))
                              .where(Sale.shift_id == shift.id)).one()
        open_shifts.append({"user_name": shift.user_name, "branch": shift.branch.name,
                            "opened_at": shift.opened_at.isoformat(), "receipts": int(n), "sales": int(total)})

    def count(model, *where):
        query = select(func.count()).select_from(model).where(model.org_id == org, *where)
        return int(db.scalar(query.where(model.branch_id == branch_id) if branch_id else query))

    owed = balances_query(org).subquery()
    debtors, owed_total = db.execute(select(func.count(), func.coalesce(func.sum(owed.c.balance), 0))
                                     .where(owed.c.balance > 0)).one()

    # Running low: at or below the reorder level, per branch.
    branch_query = select(Branch.id).where(Branch.org_id == org, Branch.is_active.is_(True))
    branch_ids = [branch_id] if branch_id else list(db.scalars(branch_query))
    watched = db.scalars(select(Product).where(Product.org_id == org, Product.is_active.is_(True),
                                               Product.reorder_level.is_not(None))).all()
    low = 0
    if watched and branch_ids:
        stock = {(b, p): q for b, p, q in db.execute(
            select(StockMovement.branch_id, StockMovement.product_id, func.sum(StockMovement.quantity))
            .where(StockMovement.org_id == org, StockMovement.branch_id.in_(branch_ids),
                   StockMovement.product_id.in_([p.id for p in watched]))
            .group_by(StockMovement.branch_id, StockMovement.product_id))}
        low = sum(1 for b in branch_ids for p in watched if stock.get((b, p.id), Decimal(0)) <= p.reorder_level)

    return {
        "today": {**totals(day_start, tomorrow), "day": on.isoformat()},
        "yesterday": totals(_start(on - timedelta(days=1)), day_start),
        "month": {**totals(month_start, tomorrow), "profit": whole(Decimal(profit or 0)) - whole(Decimal(profit_back or 0)),
                  "profit_complete": int(unknown) == 0},
        "series": series,
        "top_products": [{"product_id": str(pid), "name": name, "unit": unit,
                          "quantity": format(Decimal(q).normalize(), "f"), "sales": int(t)}
                         for pid, name, unit, q, t in top],
        "payments_today": {m: int(v) - (int(change) if m == "cash" else 0) for m, v in methods},
        "open_shifts": open_shifts,
        "pending_returns": count(CreditNote, CreditNote.status == "pending"),
        "waiting_deliveries": count(Delivery, Delivery.status.in_(("waiting", "on_the_way"))),
        "held_baskets": count(HeldBasket),
        "low_stock": low,
        "debtors": {"customers": int(debtors), "total": int(owed_total)},
    }
