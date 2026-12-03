"""Financial trends, worked out from the journal lines month by month: profit and loss by month or quarter, margins,
cash (its balance, how fast it is used, how long it lasts), each month against the same month last year, where income
and costs come from (sales, the till, payroll, Service Desk, Campus...), and customers and suppliers (the biggest, their
share, how long customers take to pay). Also as an Excel workbook."""

import io
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Account, Business, Contact, Journal, JournalLine
from ..service import natural, today
from .api import tenant_db

router = APIRouter(prefix="/api/reports")

GROUPS = {"income": "income", "other_income": "other_income", "cost_of_sales": "cost_of_sales", "expense": "expenses",
          "other_expense": "other_expenses"}
COSTS = ("cost_of_sales", "expenses", "other_expenses")
INCOMES = ("income", "other_income")
# Where a journal comes from, as people say it.
SOURCE_GROUP = {"invoice": "sales", "payment": "sales", "bill": "purchases", "expense": "expenses", "pos": "pos",
                "payroll": "payroll", "desk": "desk", "campus": "campus", "manual": "other", "opening": "other",
                "void": "other"}
SOURCE_ORDER = ("sales", "pos", "campus", "purchases", "expenses", "payroll", "desk", "other")
TOP = 5


def _month(d: date) -> date:
    return date(d.year, d.month, 1)


def _add_months(d: date, n: int) -> date:
    k = d.year * 12 + d.month - 1 + n
    return date(k // 12, k % 12 + 1, 1)


def _month_end(m: date) -> date:
    return _add_months(m, 1) - timedelta(days=1)


@dataclass
class Period:
    key: str
    start: date
    end: date
    months: list[date]


def _periods(last: date, count: int, by: str) -> list[Period]:
    """The months (or quarters of three months) of the window, oldest first, ending with the month of `last`."""
    first = _add_months(_month(last), -(count - 1))
    months = [_add_months(first, k) for k in range(count)]
    if by == "month":
        return [Period(m.strftime("%Y-%m"), m, _month_end(m), [m]) for m in months]
    out = []
    for k in range(0, count, 3):
        chunk = months[k:k + 3]
        out.append(Period(f"{chunk[0]:%Y-%m}/{chunk[-1]:%Y-%m}", chunk[0], _month_end(chunk[-1]), chunk))
    return out


def _movements(db: Session, org_id: uuid.UUID, since: date, until: date):
    """Debits and credits by account, month, where the journal came from, and contact. A reversal ("void") counts where
    the journal it undoes came from."""
    month = func.date_trunc("month", Journal.date).label("month")
    base = (select(JournalLine.account_id, month, Journal.source, Journal.contact_id, func.sum(JournalLine.debit),
                   func.sum(JournalLine.credit))
            .join(Journal, Journal.id == JournalLine.journal_id)
            .where(Journal.org_id == org_id, Journal.date >= since, Journal.date <= until))
    rows = list(db.execute(base.where(Journal.source != "void").group_by(JournalLine.account_id, month, Journal.source,
                                                                          Journal.contact_id)).all())
    undone = Journal.__table__.alias("undone")
    voided = (select(JournalLine.account_id, month, func.coalesce(undone.c.source, "void"), Journal.contact_id,
                     func.sum(JournalLine.debit), func.sum(JournalLine.credit))
              .join(Journal, Journal.id == JournalLine.journal_id)
              .outerjoin(undone, undone.c.reversed_by == Journal.id)
              .where(Journal.org_id == org_id, Journal.date >= since, Journal.date <= until, Journal.source == "void")
              .group_by(JournalLine.account_id, month, undone.c.source, Journal.contact_id))
    rows += db.execute(voided).all()
    return [(account_id, _month(m.date() if hasattr(m, "date") else m), source, contact_id, int(debit or 0), int(credit or 0))
            for account_id, m, source, contact_id, debit, credit in rows]


def _pct(part: int, whole: int) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


def trends(db: Session, org_id: uuid.UUID, last: date, count: int, by: str) -> dict:
    b = db.get(Business, org_id)
    periods = _periods(last, count, by)
    start, end = periods[0].start, periods[-1].end
    year_ago = _add_months(start, -12)
    accounts = {a.id: a for a in db.scalars(select(Account).where(Account.org_id == org_id))}
    moves = _movements(db, org_id, year_ago, end)
    month_index = {m: i for i, p in enumerate(periods) for m in p.months}

    # ---- profit and loss by period, account by account ----
    per_account: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0] * len(periods))
    monthly_pl: dict[date, dict[str, int]] = defaultdict(lambda: {g: 0 for g in GROUPS.values()})  # for last year too
    sources: dict[str, dict[str, list[int]]] = {"income": defaultdict(lambda: [0] * len(periods)),
                                                "costs": defaultdict(lambda: [0] * len(periods))}
    customers: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0] * len(periods))
    suppliers: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0] * len(periods))
    cash_change = [0] * len(periods)
    cash_month: dict[date, int] = defaultdict(int)
    for account_id, m, source, contact_id, debit, credit in moves:
        a = accounts.get(account_id)
        if a is None:
            continue
        value = natural(a, debit, credit)
        i = month_index.get(m)
        if a.type in ("income", "expense") and a.detail in GROUPS:
            group = GROUPS[a.detail]
            monthly_pl[m][group] += value
            if i is not None:
                per_account[account_id][i] += value
                side = "income" if group in INCOMES else "costs"
                sources[side][SOURCE_GROUP.get(source, "other")][i] += value
                if contact_id and side == "income":
                    customers[contact_id][i] += value
                elif contact_id:
                    suppliers[contact_id][i] += value
        elif a.detail in ("bank", "cash") and i is not None:
            cash_change[i] += value
            cash_month[m] += value

    groups: dict[str, list[dict]] = {g: [] for g in GROUPS.values()}
    for account_id, values in per_account.items():
        a = accounts[account_id]
        if any(values):
            groups[GROUPS[a.detail]].append({"code": a.code, "name": a.name, "values": values, "total": sum(values)})
    for rows in groups.values():
        rows.sort(key=lambda r: r["code"])
    totals = {g: [sum(r["values"][i] for r in rows) for i in range(len(periods))] for g, rows in groups.items()}
    n = len(periods)
    gross = [totals["income"][i] - totals["cost_of_sales"][i] for i in range(n)]
    operating = [gross[i] - totals["expenses"][i] for i in range(n)]
    net = [operating[i] + totals["other_income"][i] - totals["other_expenses"][i] for i in range(n)]
    income_all = [totals["income"][i] + totals["other_income"][i] for i in range(n)]
    costs_all = [totals["cost_of_sales"][i] + totals["expenses"][i] + totals["other_expenses"][i] for i in range(n)]

    # ---- cash: the balance at the end of each period, the change, the burn and how long the cash lasts ----
    cash_ids = [i for i, a in accounts.items() if a.detail in ("bank", "cash")]
    opening = 0
    if cash_ids:
        for account_id, debit, credit in db.execute(
            select(JournalLine.account_id, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
            .join(Journal, Journal.id == JournalLine.journal_id)
            .where(Journal.org_id == org_id, Journal.date < start, JournalLine.account_id.in_(cash_ids))
            .group_by(JournalLine.account_id)
        ).all():
            opening += natural(accounts[account_id], int(debit or 0), int(credit or 0))
    balance, running = [], opening
    for change in cash_change:
        running += change
        balance.append(running)
    # The average monthly change over the window's last three months.
    recent_months = [m for p in periods for m in p.months][-3:]
    recent = sum(cash_month[m] for m in recent_months)
    monthly_change = round(recent / len(recent_months))
    burn = -monthly_change if monthly_change < 0 else 0
    runway = round(balance[-1] / burn, 1) if burn and balance[-1] > 0 else None

    # ---- each month against the same month last year ----
    yoy = []
    for m in [mm for p in periods for mm in p.months][-12:]:
        now, then = monthly_pl.get(m), monthly_pl.get(_add_months(m, -12))

        def figures(pl):
            if pl is None:
                return {"income": 0, "costs": 0, "profit": 0}
            inc = pl["income"] + pl["other_income"]
            cost = pl["cost_of_sales"] + pl["expenses"] + pl["other_expenses"]
            return {"income": inc, "costs": cost, "profit": inc - cost}

        a, z = figures(now), figures(then)
        yoy.append({"month": m.strftime("%Y-%m"), "this": a, "last": z,
                    "change": {k: _pct(a[k] - z[k], abs(z[k])) for k in a}})

    # ---- customers and suppliers: the biggest, their share; days to get paid ----
    def ranked(table: dict[uuid.UUID, list[int]], whole: list[int]) -> dict:
        names = {c.id: c.name for c in db.scalars(select(Contact).where(Contact.id.in_(list(table))))} if table else {}
        order = sorted(table, key=lambda k: -sum(table[k]))
        rows = [{"name": names.get(k, "—"), "values": table[k], "total": sum(table[k]),
                 "share": _pct(sum(table[k]), sum(whole))} for k in order[:TOP]]
        rest = [sum(table[k][i] for k in order[TOP:]) for i in range(n)]
        named = [sum(table[k][i] for k in table) for i in range(n)]
        return {"top": rows, "others": {"values": rest, "total": sum(rest)},
                "without_contact": [whole[i] - named[i] for i in range(n)]}

    receivable = [i for i, a in accounts.items() if a.key == "receivable"]
    days_to_pay = []
    for p, sales in zip(periods, income_all):
        owed = 0
        if receivable:
            d, c = db.execute(select(func.sum(JournalLine.debit), func.sum(JournalLine.credit))
                              .join(Journal, Journal.id == JournalLine.journal_id)
                              .where(Journal.org_id == org_id, Journal.date <= p.end, JournalLine.account_id.in_(receivable))).one()
            owed = int(d or 0) - int(c or 0)
        days = (p.end - p.start).days + 1
        days_to_pay.append(round(owed * days / sales) if sales > 0 and owed > 0 else (0 if owed <= 0 else None))

    source_rows = {side: [{"source": s, "values": table[s], "total": sum(table[s])} for s in SOURCE_ORDER if any(table.get(s, []))]
                   for side, table in sources.items()}
    return {
        "currency": b.currency, "by": by, "until": end.isoformat(), "since": start.isoformat(),
        "periods": [{"key": p.key, "start": p.start.isoformat(), "end": p.end.isoformat()} for p in periods],
        "pnl": {"groups": groups, "totals": totals, "gross_profit": gross, "operating_profit": operating, "net_profit": net,
                "income": income_all, "costs": costs_all},
        "margins": {"gross": [_pct(gross[i], totals["income"][i]) for i in range(n)],
                    "operating": [_pct(operating[i], totals["income"][i]) for i in range(n)],
                    "net": [_pct(net[i], income_all[i]) for i in range(n)]},
        "cash": {"opening": opening, "balance": balance, "change": cash_change, "monthly_change": monthly_change,
                 "burn": burn, "runway_months": runway},
        "yoy": yoy,
        "sources": source_rows,
        "customers": ranked(customers, income_all),
        "suppliers": ranked(suppliers, costs_all),
        "days_to_get_paid": days_to_pay,
    }


def _window(months: int, until: date | None) -> tuple[date, int]:
    return (until or today()), months if months in (6, 12, 24) else 12


@router.get("/trends")
def get_trends(months: int = Query(12, ge=6, le=24), by: Literal["month", "quarter"] = "month", until: date | None = None,
               person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    last, count = _window(months, until)
    return trends(db, person.org_id, last, count, by)


# ---------- the workbook ----------

LABELS = {
    "income": "Income", "cost_of_sales": "Cost of sales", "expenses": "Expenses", "other_income": "Other income",
    "other_expenses": "Other expenses", "sales": "Invoices", "pos": "Till (Nezal POS)", "campus": "Fees (Nezal Campus)",
    "purchases": "Bills", "payroll": "Payroll (Nezal HR)", "desk": "Payment requests (Service Desk)", "other": "Other journals",
}


@router.get("/trends.xlsx")
def trends_xlsx(months: int = Query(12, ge=6, le=24), by: Literal["month", "quarter"] = "month", until: date | None = Query(None),
                person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    last, count = _window(months, until)
    t = trends(db, person.org_id, last, count, by)
    heads = [p["key"] for p in t["periods"]]
    bold = Font(bold=True)
    wb = Workbook()

    def sheet(title: str, first: str, rows: list[tuple[str, list, bool]], total: bool = True):
        ws = wb.create_sheet(title)
        ws.append([first, *heads, *(["Total"] if total else [])])
        for cell in ws[1]:
            cell.font = bold
        for label, values, strong in rows:
            ws.append([label, *values, *([sum(v or 0 for v in values)] if total else [])])
            if strong:
                for cell in ws[ws.max_row]:
                    cell.font = bold
        ws.column_dimensions["A"].width = 38
        for k in range(2, len(heads) + 3):
            ws.column_dimensions[get_column_letter(k)].width = 14
        ws.freeze_panes = "B2"

    p = t["pnl"]
    rows = []
    for g in ("income", "cost_of_sales", "expenses", "other_income", "other_expenses"):
        for r in p["groups"][g]:
            rows.append((f"{r['code']} {r['name']}", r["values"], False))
        rows.append((f"Total {LABELS[g].lower()}", p["totals"][g], True))
        if g == "cost_of_sales":
            rows.append(("Gross profit", p["gross_profit"], True))
        if g == "expenses":
            rows.append(("Operating profit", p["operating_profit"], True))
    rows.append(("Net profit", p["net_profit"], True))
    sheet("Profit and loss", f"Account ({t['currency']})", rows)
    sheet("Margins", "Margin (%)", [("Gross margin", t["margins"]["gross"], False), ("Operating margin", t["margins"]["operating"], False),
                                    ("Net margin", t["margins"]["net"], False)], total=False)
    c = t["cash"]
    sheet("Cash", f"Cash ({t['currency']})", [("Change in the period", c["change"], False), ("Balance at the end", c["balance"], True)],
          total=False)
    ws = wb["Cash"]
    ws.append([])
    ws.append(["Average monthly change, last 3 months", c["monthly_change"]])
    ws.append(["Months the cash lasts at that rate", c["runway_months"] if c["runway_months"] is not None else "not using cash"])
    ws = wb.create_sheet("Year on year")
    ws.append(["Month", "Income", "Income a year before", "Costs", "Costs a year before", "Profit", "Profit a year before"])
    for cell in ws[1]:
        cell.font = bold
    for y in t["yoy"]:
        ws.append([y["month"], y["this"]["income"], y["last"]["income"], y["this"]["costs"], y["last"]["costs"], y["this"]["profit"],
                   y["last"]["profit"]])
    ws.column_dimensions["A"].width = 12
    sheet("Where it comes from", "Source", [(f"Income · {LABELS[r['source']]}", r["values"], False) for r in t["sources"]["income"]]
          + [(f"Costs · {LABELS[r['source']]}", r["values"], False) for r in t["sources"]["costs"]])
    for key, title in (("customers", "Customers"), ("suppliers", "Suppliers")):
        x = t[key]
        sheet(title, f"{title[:-1]} ({t['currency']})", [(r["name"], r["values"], False) for r in x["top"]]
              + [("Others", x["others"]["values"], False), ("Not linked to a contact", x["without_contact"], False)])
    sheet("Days to get paid", "Days", [("Customers take on average", t["days_to_get_paid"], False)], total=False)
    del wb["Sheet"]
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    name = f"trends-{t['until']}.xlsx"
    return StreamingResponse(out, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
