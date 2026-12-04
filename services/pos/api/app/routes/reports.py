"""/api/reports: sales by day, branch and cashier; payment methods; products with profit.

Every report takes a date range (days in Kigali time) and an optional branch, and can be
downloaded as CSV (?format=csv), which opens in Excel. Owners and administrators only.
"""

import csv
import io
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import Branch, CreditNote, CreditNoteLine, Sale, SaleLine, SalePayment
from ..pricing import TIMEZONE, today, whole
from .api import problem, tenant_db

router = APIRouter(prefix="/api/reports")


def footer(writer, person: Person, db: Session) -> None:
    """The "Nezal POS" line, last, after an empty row (unless the company pays and hid it)."""
    from ..brand import tagline
    from ..models import Business

    b = db.get(Business, person.org_id)
    if b is None or b.show_tagline:
        writer.writerow([])
        writer.writerow([tagline(person.locale)])


def _range(start: date | None, end: date | None) -> tuple[date, date, datetime, datetime]:
    start = start or today()
    end = end or start
    if end < start:
        raise problem(422, "bad_range", "to")
    if (end - start).days > 366:
        raise problem(422, "range_too_long", "to")
    return start, end, datetime.combine(start, time(0), tzinfo=TIMEZONE), \
        datetime.combine(end + timedelta(days=1), time(0), tzinfo=TIMEZONE)


def _sales_filter(query, person: Person, since: datetime, until: datetime, branch_id: uuid.UUID | None):
    query = query.where(Sale.org_id == person.org_id, Sale.created_at >= since, Sale.created_at < until)
    if branch_id is not None:
        query = query.where(Sale.branch_id == branch_id)
    return query


def _csv(name: str, start: date, end: date, header: list[str], rows: list[list], person: Person, db: Session) -> Response:
    out = io.StringIO()
    out.write("﻿")  # lets Excel read accents (é, ï) correctly
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(rows)
    footer(writer, person, db)
    filename = f"nezal-{name}-{start.isoformat()}-to-{end.isoformat()}.csv"
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


DAY = func.date(func.timezone("Africa/Kigali", Sale.created_at))


@router.get("/daily")
def daily(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    branch_id: uuid.UUID | None = None, format: str = "json",
    person: Person = Depends(manager), db: Session = Depends(tenant_db),
):
    """Per day, branch and cashier: receipts, sales before discounts, discounts, delivery, total,
    refunds (approved returns, on the day and by the person who approved them), VAT and net."""
    start, end, since, until = _range(start, end)
    query = _sales_filter(
        select(DAY.label("day"), Branch.name, Sale.user_name, func.count(Sale.id), func.sum(Sale.subtotal),
               func.sum(Sale.discount), func.sum(Sale.delivery_fee), func.sum(Sale.total), func.sum(Sale.vat))
        .join(Branch, Branch.id == Sale.branch_id),
        person, since, until, branch_id,
    ).group_by(DAY, Branch.name, Sale.user_name)
    table: dict[tuple, dict] = {}
    for d, b, u, n, sub, dc, dl, t, v in db.execute(query):
        table[(d, b, u)] = {"receipts": n, "subtotal": int(sub), "discount": int(dc), "delivery": int(dl),
                            "total": int(t), "refunds": 0, "vat": int(v)}
    for d, b, u, refunds, rvat in db.execute(_refunds(person, since, until, branch_id)):
        row = table.setdefault((d, b, u), {"receipts": 0, "subtotal": 0, "discount": 0, "delivery": 0, "total": 0,
                                           "refunds": 0, "vat": 0})
        row["refunds"] += int(refunds)
        row["vat"] -= int(rvat)
    rows = [{"day": d.isoformat(), "branch": b, "cashier": u, **v, "net": v["total"] - v["refunds"] - v["vat"]}
            for (d, b, u), v in sorted(table.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or ""))]
    keys = ["day", "branch", "cashier", "receipts", "subtotal", "discount", "delivery", "total", "refunds", "vat", "net"]
    totals = {k: sum(r[k] for r in rows) for k in keys[3:]}
    if format == "csv":
        return _csv("sales-by-day", start, end, keys, [[r[k] for k in keys] for r in rows] + [["TOTAL", "", ""] + [totals[k] for k in keys[3:]]], person, db)
    return {"from": start, "to": end, "rows": rows, "totals": totals}


REFUND_DAY = func.date(func.timezone("Africa/Kigali", CreditNote.decided_at))


def _refunds(person: Person, since: datetime, until: datetime, branch_id: uuid.UUID | None):
    query = (select(REFUND_DAY, Branch.name, CreditNote.decided_by_name, func.sum(CreditNote.total), func.sum(CreditNote.vat))
             .join(Branch, Branch.id == CreditNote.branch_id)
             .where(CreditNote.org_id == person.org_id, CreditNote.status == "approved",
                    CreditNote.decided_at >= since, CreditNote.decided_at < until))
    if branch_id is not None:
        query = query.where(CreditNote.branch_id == branch_id)
    return query.group_by(REFUND_DAY, Branch.name, CreditNote.decided_by_name)


@router.get("/payments")
def payments(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    branch_id: uuid.UUID | None = None, format: str = "json",
    person: Person = Depends(manager), db: Session = Depends(tenant_db),
):
    """Money in by payment method; cash is shown after change given back, to match the drawer.
    "account" is what was sold on account; debt payments are what customers paid towards it."""
    from .customers import payments_between

    start, end, since, until = _range(start, end)
    query = _sales_filter(
        select(SalePayment.method, func.count(SalePayment.id), func.sum(SalePayment.amount))
        .join(Sale, Sale.id == SalePayment.sale_id), person, since, until, branch_id,
    ).group_by(SalePayment.method).order_by(SalePayment.method)
    change = db.scalar(_sales_filter(select(func.coalesce(func.sum(Sale.change), 0)), person, since, until, branch_id))
    refund_query = select(CreditNote.refund_method, func.sum(CreditNote.total)).where(
        CreditNote.org_id == person.org_id, CreditNote.status == "approved",
        CreditNote.decided_at >= since, CreditNote.decided_at < until)
    if branch_id is not None:
        refund_query = refund_query.where(CreditNote.branch_id == branch_id)
    refunds = {m: int(v) for m, v in db.execute(refund_query.group_by(CreditNote.refund_method))}
    found = {method: (count, int(amount)) for method, count, amount in db.execute(query)}
    collected = payments_between(db, person, since, until, branch_id)
    rows = []
    for method in sorted(set(found) | set(refunds) | set(collected)):
        count, amount = found.get(method, (0, 0))
        given_back = int(change) if method == "cash" else 0
        refunded = refunds.get(method, 0)
        debt_count, debt = collected.get(method, (0, 0))
        rows.append({"method": method, "payments": count + debt_count, "received": amount, "change": given_back,
                     "refunds": refunded, "debt_payments": debt, "net": amount - given_back - refunded + debt})
    keys = ["method", "payments", "received", "change", "refunds", "debt_payments", "net"]
    totals = {k: sum(r[k] for r in rows) for k in keys[1:]}
    if format == "csv":
        return _csv("payments", start, end, keys, [[r[k] for k in keys] for r in rows] + [["TOTAL"] + [totals[k] for k in keys[1:]]], person, db)
    return {"from": start, "to": end, "rows": rows, "totals": totals}


@router.get("/products")
def products(
    start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
    branch_id: uuid.UUID | None = None, format: str = "json",
    person: Person = Depends(manager), db: Session = Depends(tenant_db),
):
    """Best sellers first: quantity, sales, VAT, cost (last purchase price) and profit before VAT."""
    start, end, since, until = _range(start, end)
    cost = func.sum(case((SaleLine.unit_cost.is_not(None), SaleLine.quantity * SaleLine.unit_cost), else_=0))
    unknown = func.sum(case((SaleLine.unit_cost.is_(None), 1), else_=0))
    query = _sales_filter(
        select(SaleLine.product_id, func.max(SaleLine.name), func.max(SaleLine.sku), func.max(SaleLine.unit),
               func.sum(SaleLine.quantity), func.sum(SaleLine.total), func.sum(SaleLine.vat), cost, unknown)
        .join(Sale, Sale.id == SaleLine.sale_id), person, since, until, branch_id,
    ).group_by(SaleLine.product_id).order_by(func.sum(SaleLine.total).desc())
    back_query = (select(CreditNoteLine.product_id, func.sum(CreditNoteLine.quantity), func.sum(CreditNoteLine.amount),
                         func.sum(CreditNoteLine.vat),
                         func.sum(case((CreditNoteLine.unit_cost.is_not(None),
                                        CreditNoteLine.quantity * CreditNoteLine.unit_cost), else_=0)))
                  .join(CreditNote, CreditNote.id == CreditNoteLine.credit_note_id)
                  .where(CreditNote.org_id == person.org_id, CreditNote.status == "approved",
                         CreditNote.decided_at >= since, CreditNote.decided_at < until))
    if branch_id is not None:
        back_query = back_query.where(CreditNote.branch_id == branch_id)
    back = {pid: (q, a, v, c) for pid, q, a, v, c in db.execute(back_query.group_by(CreditNoteLine.product_id))}
    rows = []
    for product_id, name, sku, unit, qty, sales, vat, total_cost, missing in db.execute(query):
        bq, ba, bv, bc = back.get(product_id, (0, 0, 0, 0))
        qty, sales, vat = Decimal(qty) - Decimal(bq or 0), int(sales) - int(ba or 0), int(vat) - int(bv or 0)
        total_cost = Decimal(total_cost or 0) - Decimal(bc or 0)
        net = int(sales) - int(vat)
        cost_value = whole(Decimal(total_cost or 0))
        rows.append({
            "product_id": str(product_id), "product": name, "sku": sku, "unit": unit,
            "quantity": format_qty(qty), "sales": int(sales), "vat": int(vat), "net": net,
            "cost": cost_value, "profit": net - cost_value, "cost_known": int(missing) == 0,
        })
    keys = ["product", "sku", "unit", "quantity", "sales", "vat", "net", "cost", "profit"]
    totals = {k: sum(r[k] for r in rows) for k in ["sales", "vat", "net", "cost", "profit"]}
    if format == "csv":
        return _csv("products", start, end, keys + ["cost_known"],
                    [[r[k] for k in keys] + ["yes" if r["cost_known"] else "no"] for r in rows], person, db)
    return {"from": start, "to": end, "rows": rows, "totals": totals}


def format_qty(value) -> str:
    return format(Decimal(value or 0).normalize(), "f")
