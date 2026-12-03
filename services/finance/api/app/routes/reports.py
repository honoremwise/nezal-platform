"""Reports, worked out from the journal lines: the dashboard, profit and loss, balance sheet, cash flow, trial balance,
aged receivables and payables, the VAT summary, and budgets against what was spent."""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Account, Bill, Budget, Business, Invoice, Journal, JournalLine
from ..service import account_of, audit, balances, natural, problem, today, year_start
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api/reports")

GROUPS = {"income": "income", "other_income": "other_income", "cost_of_sales": "cost_of_sales", "expense": "expenses",
          "other_expense": "other_expenses"}


def _accounts(db: Session, org_id: uuid.UUID) -> list[Account]:
    return list(db.scalars(select(Account).where(Account.org_id == org_id).order_by(Account.code)))


def _period(b: Business, since: date | None, until: date | None) -> tuple[date, date]:
    until = until or today()
    return since or year_start(b, until), until


def profit_and_loss(db: Session, org_id: uuid.UUID, since: date, until: date) -> dict:
    accounts = [a for a in _accounts(db, org_id) if a.type in ("income", "expense")]
    bal = balances(db, org_id, until=until, since=since, accounts=[a.id for a in accounts])
    groups: dict[str, list[dict]] = {g: [] for g in GROUPS.values()}
    for a in accounts:
        value = natural(a, *bal.get(a.id, (0, 0)))
        if value:
            groups[GROUPS[a.detail]].append({"id": str(a.id), "code": a.code, "name": a.name, "amount": value})
    total = {g: sum(x["amount"] for x in rows) for g, rows in groups.items()}
    gross = total["income"] - total["cost_of_sales"]
    operating = gross - total["expenses"]
    net = operating + total["other_income"] - total["other_expenses"]
    return {"since": since.isoformat(), "until": until.isoformat(), "groups": groups, "totals": total,
            "gross_profit": gross, "operating_profit": operating, "net_profit": net}


@router.get("/profit-and-loss")
def pnl(since: date | None = None, until: date | None = None, compare: bool = False,
        person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Income less costs in the period (the financial year so far by default); compare: the same length just before."""
    since, until = _period(db.get(Business, person.org_id), since, until)
    out = profit_and_loss(db, person.org_id, since, until)
    if compare:
        days = (until - since).days + 1
        out["previous"] = profit_and_loss(db, person.org_id, since - timedelta(days=days), since - timedelta(days=1))
    return out


def balance_sheet(db: Session, org_id: uuid.UUID, at: date) -> dict:
    b = db.get(Business, org_id)
    accounts = _accounts(db, org_id)
    bal = balances(db, org_id, until=at)
    sections: dict[str, list[dict]] = {"asset": [], "liability": [], "equity": []}
    for a in accounts:
        if a.type in sections:
            value = natural(a, *bal.get(a.id, (0, 0)))
            if value:
                sections[a.type].append({"id": str(a.id), "code": a.code, "name": a.name, "detail": a.detail, "amount": value})
    # Profit of this financial year so far, and of the years before (not yet moved to retained earnings by a journal).
    start = year_start(b, at)
    this_year = profit_and_loss(db, org_id, start, at)["net_profit"]
    before = profit_and_loss(db, org_id, date(1900, 1, 1), start - timedelta(days=1))["net_profit"]
    if before:
        sections["equity"].append({"id": None, "code": "", "name": "Profit of earlier years", "detail": "retained", "amount": before})
    sections["equity"].append({"id": None, "code": "", "name": "Profit of this year", "detail": "current", "amount": this_year})
    total = {k: sum(x["amount"] for x in v) for k, v in sections.items()}
    return {"at": at.isoformat(), "sections": sections, "totals": total,
            "balanced": total["asset"] == total["liability"] + total["equity"]}


@router.get("/balance-sheet")
def bs(at: date | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return balance_sheet(db, person.org_id, at or today())


@router.get("/trial-balance")
def trial_balance(at: date | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    at = at or today()
    bal = balances(db, person.org_id, until=at)
    rows = []
    for a in _accounts(db, person.org_id):
        d, c = bal.get(a.id, (0, 0))
        if d or c:
            net = d - c
            rows.append({"id": str(a.id), "code": a.code, "name": a.name, "type": a.type,
                         "debit": net if net > 0 else 0, "credit": -net if net < 0 else 0})
    return {"at": at.isoformat(), "rows": rows, "debit": sum(r["debit"] for r in rows), "credit": sum(r["credit"] for r in rows)}


@router.get("/cash-flow")
def cash_flow(since: date | None = None, until: date | None = None, person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    """Money in and out of the bank, mobile money and cash accounts, by what it was for: operating (sales, costs,
    customers, vendors, VAT, payroll), investing (equipment) and financing (owners, loans)."""
    since, until = _period(db.get(Business, person.org_id), since, until)
    accounts = {a.id: a for a in _accounts(db, person.org_id)}
    cash_ids = [i for i, a in accounts.items() if a.detail in ("bank", "cash")]
    opening = sum(natural(accounts[i], *v) for i, v in balances(db, person.org_id, until=since - timedelta(days=1), accounts=cash_ids).items())
    sections: dict[str, dict[str, int]] = {"operating": {}, "investing": {}, "financing": {}}
    journals = db.scalars(select(Journal).where(Journal.org_id == person.org_id, Journal.date >= since, Journal.date <= until)).all()
    for j in journals:
        cash = sum(x.debit - x.credit for x in j.lines if x.account_id in cash_ids)
        if not cash:
            continue
        others = [x for x in j.lines if x.account_id not in cash_ids]
        weight = sum(abs(x.debit - x.credit) for x in others) or 1
        for x in others:
            a = accounts[x.account_id]
            share = round(cash * abs(x.debit - x.credit) / weight)
            part = ("investing" if a.detail == "fixed_asset" else
                    "financing" if a.detail in ("equity", "long_term_liability") else "operating")
            label = {"receivable": "From customers", "payable": "To vendors", "vat_in": "VAT", "vat_out": "VAT",
                     "payroll": "Payroll"}.get(a.detail, a.name)
            sections[part][label] = sections[part].get(label, 0) + share
    out = {k: [{"name": n, "amount": v} for n, v in sorted(d.items(), key=lambda kv: kv[1])] for k, d in sections.items()}
    totals = {k: sum(v.values()) for k, v in sections.items()}
    closing = opening + sum(totals.values())
    return {"since": since.isoformat(), "until": until.isoformat(), "opening": opening, "sections": out, "totals": totals,
            "change": sum(totals.values()), "closing": closing}


def _aged(db: Session, org_id: uuid.UUID, model, at: date) -> dict:
    buckets = ("current", "1_30", "31_60", "61_90", "over_90")
    rows: dict[uuid.UUID, dict] = {}
    for d in db.scalars(select(model).where(model.org_id == org_id, model.status == "open", model.date <= at)):
        due = d.total - d.paid
        late = (at - d.due_date).days
        bucket = "current" if late <= 0 else "1_30" if late <= 30 else "31_60" if late <= 60 else "61_90" if late <= 90 else "over_90"
        r = rows.setdefault(d.contact_id, {"contact_id": str(d.contact_id), "contact": d.contact.name, **{k: 0 for k in buckets}, "total": 0})
        r[bucket] += due
        r["total"] += due
    out = sorted(rows.values(), key=lambda r: -r["total"])
    return {"at": at.isoformat(), "rows": out, "totals": {k: sum(r[k] for r in out) for k in (*buckets, "total")}}


@router.get("/aged-receivables")
def aged_receivables(at: date | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return _aged(db, person.org_id, Invoice, at or today())


@router.get("/aged-payables")
def aged_payables(at: date | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return _aged(db, person.org_id, Bill, at or today())


@router.get("/vat")
def vat(since: date | None = None, until: date | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """VAT on sales (output) less VAT on purchases (input) in the period (this month by default): what is due to RRA."""
    until = until or today()
    since = since or until.replace(day=1)
    out_acc = [a for a in _accounts(db, person.org_id) if a.detail in ("vat_out", "vat_in")]
    bal = balances(db, person.org_id, until=until, since=since, accounts=[a.id for a in out_acc])
    output = sum(c - d for a in out_acc if a.detail == "vat_out" for d, c in [bal.get(a.id, (0, 0))])
    input_ = sum(d - c for a in out_acc if a.detail == "vat_in" for d, c in [bal.get(a.id, (0, 0))])
    sales = db.scalar(select(func.coalesce(func.sum(Invoice.subtotal), 0)).where(
        Invoice.org_id == person.org_id, Invoice.status.in_(("open", "paid")), Invoice.date >= since, Invoice.date <= until)) or 0
    purchases = db.scalar(select(func.coalesce(func.sum(Bill.subtotal), 0)).where(
        Bill.org_id == person.org_id, Bill.status.in_(("open", "paid")), Bill.date >= since, Bill.date <= until)) or 0
    return {"since": since.isoformat(), "until": until.isoformat(), "sales": int(sales), "purchases": int(purchases),
            "output_vat": output, "input_vat": input_, "due": output - input_}


@router.get("/dashboard")
def dashboard(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The business at a glance: cash today, money in and out over 12 months, profit this year, who owes us, what we owe."""
    b = db.get(Business, person.org_id)
    now = today()
    accounts = {a.id: a for a in _accounts(db, person.org_id)}
    cash_ids = [i for i, a in accounts.items() if a.detail in ("bank", "cash")]
    bal = balances(db, person.org_id, until=now, accounts=cash_ids)
    cash = [{"id": str(i), "name": accounts[i].name, "balance": natural(accounts[i], *bal.get(i, (0, 0)))} for i in cash_ids if accounts[i].is_active]
    months = []
    first = date(now.year, now.month, 1)
    for k in range(11, -1, -1):
        y, m = (first.year * 12 + first.month - 1 - k) // 12, (first.year * 12 + first.month - 1 - k) % 12 + 1
        start = date(y, m, 1)
        end = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        p = profit_and_loss(db, person.org_id, start, min(end, now))
        months.append({"month": start.strftime("%Y-%m"), "income": p["totals"]["income"] + p["totals"]["other_income"],
                       "expenses": p["totals"]["cost_of_sales"] + p["totals"]["expenses"] + p["totals"]["other_expenses"],
                       "profit": p["net_profit"]})
    q = (select(JournalLine.debit, JournalLine.credit, Journal.date).join(Journal, Journal.id == JournalLine.journal_id)
         .where(JournalLine.org_id == person.org_id, JournalLine.account_id.in_(cash_ids or [uuid.uuid4()]),
                Journal.date >= now - timedelta(days=29), Journal.date <= now))
    flows = db.execute(q).all()
    year = profit_and_loss(db, person.org_id, year_start(b, now), now)

    def owed(model):
        rows = db.execute(select(model.total, model.paid, model.due_date).where(model.org_id == person.org_id, model.status == "open")).all()
        return {"open": sum(t - p for t, p, _d in rows), "overdue": sum(t - p for t, p, d in rows if d < now),
                "count": len(rows), "overdue_count": sum(1 for _t, _p, d in rows if d < now)}

    return {"cash": cash, "cash_total": sum(c["balance"] for c in cash), "months": months,
            "in_30": sum(d for d, _c, _x in flows), "out_30": sum(c for _d, c, _x in flows),
            "year": {"since": year["since"], "income": year["totals"]["income"] + year["totals"]["other_income"],
                     "expenses": year["totals"]["cost_of_sales"] + year["totals"]["expenses"] + year["totals"]["other_expenses"],
                     "profit": year["net_profit"]},
            "receivables": owed(Invoice), "payables": owed(Bill), "drafts": {
                "invoices": db.scalar(select(func.count()).select_from(Invoice).where(Invoice.org_id == person.org_id, Invoice.status == "draft")) or 0,
                "bills": db.scalar(select(func.count()).select_from(Bill).where(Bill.org_id == person.org_id, Bill.status == "draft")) or 0}}


# ---------- budgets ----------

class BudgetIn(BaseModel):
    year: int = Field(ge=2020, le=2100)
    account_id: uuid.UUID
    amounts: list[int] = Field(min_length=12, max_length=12)


def _fy_months(b: Business, year: int) -> list[date]:
    """The first day of each month of the financial year that starts in this calendar year."""
    out = []
    for k in range(12):
        n = b.fiscal_start_month - 1 + k
        out.append(date(year + n // 12, n % 12 + 1, 1))
    return out


@router.get("/budgets")
def budgets(year: int | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Each budgeted account, month by month: the budget, what was actually booked, and the difference."""
    b = db.get(Business, person.org_id)
    year = year or year_start(b, today()).year
    months = _fy_months(b, year)
    rows = []
    for bud in db.scalars(select(Budget).where(Budget.org_id == person.org_id, Budget.year == year)):
        a = db.get(Account, bud.account_id)
        actual = []
        for m in months:
            end = date(m.year + (m.month == 12), m.month % 12 + 1, 1) - timedelta(days=1)
            v = balances(db, person.org_id, until=end, since=m, accounts=[a.id]).get(a.id, (0, 0))
            actual.append(natural(a, *v))
        rows.append({"id": str(bud.id), "account_id": str(a.id), "account": f"{a.code} {a.name}", "type": a.type,
                     "budget": bud.amounts, "actual": actual, "budget_total": sum(bud.amounts), "actual_total": sum(actual)})
    rows.sort(key=lambda r: r["account"])
    return {"year": year, "months": [m.strftime("%Y-%m") for m in months], "rows": rows}


@router.put("/budgets")
def save_budget(data: BudgetIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    a = account_of(db, person.org_id, data.account_id, "account_id", types=("income", "expense"))
    if any(x < 0 for x in data.amounts):
        raise problem(422, "negative_amount", "amounts")
    bud = db.scalar(select(Budget).where(Budget.org_id == person.org_id, Budget.year == data.year, Budget.account_id == a.id))
    if bud is None:
        bud = Budget(org_id=person.org_id, year=data.year, account_id=a.id)
        db.add(bud)
    bud.amounts = data.amounts
    audit(db, person.org_id, person.email, who(person), "budget.saved", f"{data.year} · {a.code} {a.name}", total=sum(data.amounts))
    db.commit()
    return budgets(data.year, person, db)


@router.delete("/budgets/{budget_id}")
def remove_budget(budget_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    bud = db.get(Budget, budget_id)
    if bud is None or bud.org_id != person.org_id:
        raise problem(404, "not_found")
    year = bud.year
    db.delete(bud)
    db.commit()
    return budgets(year, person, db)



# ---------- spending budgets of Service Desk's sources of funds ----------

def fund_out(db: Session, f) -> dict:
    balance = None
    if f.account_id:
        a = db.get(Account, f.account_id)
        v = balances(db, f.org_id, until=today(), accounts=[a.id]).get(a.id, (0, 0))
        balance = natural(a, *v)
    left = f.budget - f.spent - f.committed if f.budget is not None else None
    account = db.get(Account, f.account_id) if f.account_id else None
    return {"id": str(f.id), "name": f.name, "account": f"{account.code} {account.name}" if account else None,
            "currency": f.currency, "year": f.year, "budget": f.budget, "spent": f.spent,
            "committed": f.committed, "left": left, "balance": balance, "is_active": f.is_active,
            "account_id": str(f.account_id) if f.account_id else None}


@router.get("/fund-budgets")
def fund_budgets(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from ..models import FundBudget

    rows = db.scalars(select(FundBudget).where(FundBudget.org_id == person.org_id, FundBudget.is_active.is_(True))
                      .order_by(FundBudget.name))
    return [fund_out(db, f) for f in rows]


class FundBudgetIn(BaseModel):
    budget: int | None = Field(default=None, ge=0)
    year: int | None = Field(default=None, ge=2000, le=2100)
    account_id: uuid.UUID | None = None  # its bank or cash account in the books; empty: unchanged


def move_fund_payments(db: Session, b: Business, f, old_id: uuid.UUID | None, new: Account) -> tuple[int, int]:
    """The money lines of this source's Service Desk payments, moved from the account they were booked on to the one
    now chosen. Older payments (before journals remembered their source) are moved when they were booked on an
    account made for this source alone (named after it). Payments in closed books stay. Returns (moved, kept)."""
    if old_id is None or old_id == new.id:
        return 0, 0
    old = db.get(Account, old_id)
    own = old is not None and old.key is None and old.name.strip().lower() == f.name.strip().lower()
    mine = Journal.fund == f.linked
    if own:
        mine = mine | Journal.fund.is_(None)
    moved = kept = 0
    for j in db.scalars(select(Journal).where(Journal.org_id == b.id, Journal.source == "desk", mine)):
        lines = db.scalars(select(JournalLine).where(JournalLine.journal_id == j.id, JournalLine.account_id == old_id)).all()
        if not lines:
            continue
        if b.closed_until and j.date <= b.closed_until:
            kept += 1
            continue
        for x in lines:
            x.account_id = new.id
        moved += 1
    db.flush()
    if own and not db.scalar(select(JournalLine.id).where(JournalLine.account_id == old_id).limit(1)):
        old.is_active = False  # made for this source only, now empty: no longer offered
    return moved, kept


@router.put("/fund-budgets/{fund_id}")
def save_fund_budget(fund_id: uuid.UUID, data: FundBudgetIn, person: Person = Depends(bookkeeper),
                     db: Session = Depends(tenant_db)):
    """The budget of a source of funds, changed here: Service Desk gets it too (requests warn when it runs out)."""
    from ..events import record
    from ..models import FundBudget

    f = db.get(FundBudget, fund_id)
    if f is None or f.org_id != person.org_id:
        raise problem(404, "not_found")
    moved = kept = 0
    if data.account_id and data.account_id != f.account_id:
        new = account_of(db, person.org_id, data.account_id, "account_id", details=("bank", "cash"))
        moved, kept = move_fund_payments(db, db.get(Business, person.org_id), f, f.account_id, new)
        audit(db, person.org_id, person.email, who(person), "fund_budget.account", f.name, account=f"{new.code} {new.name}",
              moved=moved, kept=kept)
        f.account_id = new.id
    if (f.budget, f.year) != (data.budget, (data.year or today().year) if data.budget is not None else None):
        f.budget = data.budget
        f.year = (data.year or today().year) if data.budget is not None else None
        record(db, "finance.fund_budget.changed", person.org_id, fund_id=f.linked.split(":", 1)[1], budget=f.budget, year=f.year,
               by=person.email)
        audit(db, person.org_id, person.email, who(person), "fund_budget.saved", f.name, budget=f.budget, year=f.year)
    db.commit()
    return {**fund_out(db, f), "moved": moved, "kept": kept}
