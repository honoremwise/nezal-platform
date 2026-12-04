"""Group reports: profit and loss, and balance sheet, of a parent company and the companies in its group (set by their
owner in the Nezal account), side by side and added up, each converted to the parent's currency at the rate of the last
day. What the group's companies sold to or bought from each other is removed (eliminations): from income and costs
(profit and loss) and from receivables and payables (balance sheet). A company's customer or vendor is another company
of the group when its TIN is that company's, or it is marked as that company. A difference between what one company
says it is owed and what the other says it owes (not yet recorded on one side) is shown."""

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..currency import base_total, conv, rate_on
from ..db import tenant_session
from ..models import Account, Bill, BillLine, Business, Contact, GroupMember, Invoice, InvoiceLine
from ..service import problem, today, year_start
from .api import tenant_db
from .reports import balance_sheet, profit_and_loss

router = APIRouter(prefix="/api/reports")


@router.get("/group/members")
def group_members(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(GroupMember).where(GroupMember.org_id == person.org_id).order_by(GroupMember.name)).all()
    return [{"id": str(m.member_id), "slug": m.slug, "name": m.name} for m in rows]


@router.get("/group")
def group_report(report: Literal["profit-and-loss", "balance-sheet"] = "profit-and-loss", since: date | None = None,
                 until: date | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Owners and administrators of the parent company only: the group's other companies' books are not theirs to
    open one by one, only these totals."""
    if person.role not in ("owner", "admin"):
        raise problem(403, "owners_only")
    parent = db.get(Business, person.org_id)
    members = db.scalars(select(GroupMember).where(GroupMember.org_id == person.org_id).order_by(GroupMember.name)).all()
    if not members:
        raise problem(404, "no_group")
    until = until or today()
    since = since or year_start(parent, until)
    companies = [(parent.id, parent.name)] + [(m.member_id, m.name) for m in members]
    ids, tins = {cid for cid, _ in companies}, {}
    for cid, _ in companies:
        dbm = db if cid == parent.id else tenant_session(cid)
        try:
            b = dbm.get(Business, cid)
            if b is not None and b.tin:
                tins[cid] = b.tin.strip()
        finally:
            if dbm is not db:
                dbm.close()
    heads, results = [], []
    for cid, name in companies:
        dbm = db if cid == parent.id else tenant_session(cid)
        try:
            b = dbm.get(Business, cid)
            if b is None:
                heads.append({"id": str(cid), "name": name, "currency": None, "rate": None, "included": False, "note": "no_finance"})
                results.append(None)
                continue
            try:
                rate = rate_on(db, parent.id, b.currency, until) if b.currency != parent.currency else Decimal(1)
            except Exception:
                heads.append({"id": str(cid), "name": b.name, "currency": b.currency, "rate": None, "included": False, "note": "no_rate"})
                results.append(None)
                continue
            out = profit_and_loss(dbm, cid, since, until) if report == "profit-and-loss" else balance_sheet(dbm, cid, until)
            others = {t for k, t in tins.items() if k != cid}
            elim = eliminations(dbm, cid, report, since, until, ids - {cid}, others)
            heads.append({"id": str(cid), "name": b.name, "currency": b.currency, "rate": float(rate), "included": True, "note": None,
                          "within_group": {k: conv(v, rate) for k, v in elim["totals"].items()}})
            results.append((out, rate, elim["accounts"]))
        finally:
            if dbm is not db:
                dbm.close()
    n = len(companies)
    rows: dict[tuple[str, str, str], list[int]] = {}
    elims: dict[tuple[str, str, str], int] = {}
    sections = "groups" if report == "profit-and-loss" else "sections"
    for k, res in enumerate(results):
        if res is None:
            continue
        out, rate, by_account = res
        for group, lines in out[sections].items():
            for x in lines:
                key = (group, x.get("code") or "", x["name"])
                rows.setdefault(key, [0] * n)[k] += conv(x["amount"], rate)
                if x.get("id") and x["id"] in by_account:
                    elims[key] = elims.get(key, 0) - conv(by_account[x["id"]], rate)
    table = [{"group": g, "code": c, "name": nm, "values": v, "elimination": elims.get((g, c, nm), 0),
              "total": sum(v) + elims.get((g, c, nm), 0)} for (g, c, nm), v in sorted(rows.items())]
    totals: dict[str, list[int]] = {}
    elim_totals: dict[str, int] = {}
    for r in table:
        t = totals.setdefault(r["group"], [0] * n)
        for k, v in enumerate(r["values"]):
            t[k] += v
        elim_totals[r["group"]] = elim_totals.get(r["group"], 0) + r["elimination"]
    result = {"report": report, "since": since.isoformat(), "until": until.isoformat(), "currency": parent.currency,
              "companies": heads, "rows": table,
              "totals": {g: {"values": v, "elimination": elim_totals.get(g, 0), "total": sum(v) + elim_totals.get(g, 0)}
                         for g, v in totals.items()}}
    if report == "profit-and-loss":
        def g(name: str) -> list[int]:
            return totals.get(name, [0] * n)

        net = [g("income")[k] + g("other_income")[k] - g("cost_of_sales")[k] - g("expenses")[k] - g("other_expenses")[k] for k in range(n)]
        e = elim_totals.get
        net_elim = e("income", 0) + e("other_income", 0) - e("cost_of_sales", 0) - e("expenses", 0) - e("other_expenses", 0)
        result["net_profit"] = {"values": net, "elimination": net_elim, "total": sum(net) + net_elim}
    else:
        a, li, eq = totals.get("asset", [0] * n), totals.get("liability", [0] * n), totals.get("equity", [0] * n)
        ea, el = elim_totals.get("asset", 0), elim_totals.get("liability", 0)
        # What one company is owed by the group and what the others owe it should cancel out; a difference stays
        # (an invoice recorded on one side only), shown so it can be found.
        result["elimination_difference"] = ea - el
        result["balanced"] = sum(a) == sum(li) + sum(eq)
    return result


def _within(db: Session, org_id, ids: set, tins: set) -> list:
    """This company's customers and vendors that are other companies of the group."""
    match = [Contact.group_company_id.in_(ids)] if ids else []
    if tins:
        match.append(Contact.tin.in_(tins))
    if not match:
        return []
    return db.scalars(select(Contact.id).where(Contact.org_id == org_id, or_(*match))).all()


def eliminations(db: Session, org_id, report: str, since: date, until: date, ids: set, tins: set) -> dict:
    """Per account (id), the amount to take out, in the company's currency; totals: sold to and bought from the group
    (profit and loss), or owed by and owed to it (balance sheet)."""
    contacts = _within(db, org_id, ids, tins)
    accounts: dict[str, int] = {}
    totals = {"sold": 0, "bought": 0} if report == "profit-and-loss" else {"owed_by_group": 0, "owed_to_group": 0}
    if not contacts:
        return {"accounts": accounts, "totals": totals}
    if report == "profit-and-loss":
        for model, line, parent, side in ((Invoice, InvoiceLine, InvoiceLine.invoice_id, "sold"), (Bill, BillLine, BillLine.bill_id, "bought")):
            q = (select(line, model).join(model, model.id == parent)
                 .where(model.org_id == org_id, model.contact_id.in_(contacts), model.status.in_(("open", "paid")),
                        model.date >= since, model.date <= until))
            for x, d in db.execute(q):
                amount = conv(x.amount, d.rate or 1)
                accounts[str(x.account_id)] = accounts.get(str(x.account_id), 0) + amount
                totals[side] += amount
        return {"accounts": accounts, "totals": totals}
    for model, key, side in ((Invoice, "receivable", "owed_by_group"), (Bill, "payable", "owed_to_group")):
        acc = db.scalar(select(Account).where(Account.org_id == org_id, Account.key == key))
        if acc is None:
            continue
        owed = 0
        for d in db.scalars(select(model).where(model.org_id == org_id, model.contact_id.in_(contacts), model.status == "open",
                                                model.date <= until)):
            owed += (d.total - d.paid) if not d.currency else base_total(d) - (d.base_paid or 0)
        if owed:
            accounts[str(acc.id)] = owed
            totals[side] = owed
    return {"accounts": accounts, "totals": totals}
