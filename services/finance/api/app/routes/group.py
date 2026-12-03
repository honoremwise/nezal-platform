"""Group reports: profit and loss, and balance sheet, of a parent company and the companies in its group (set by their
owner in the Nezal account), side by side and added up, each converted to the parent's currency at the rate of the last
day. Amounts between the group's own companies are not removed (no eliminations): they show as they are in each one."""

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..currency import conv, rate_on
from ..db import tenant_session
from ..models import Business, GroupMember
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
            heads.append({"id": str(cid), "name": b.name, "currency": b.currency, "rate": float(rate), "included": True, "note": None})
            results.append((out, rate))
        finally:
            if dbm is not db:
                dbm.close()
    n = len(companies)
    rows: dict[tuple[str, str, str], list[int]] = {}
    sections = "groups" if report == "profit-and-loss" else "sections"
    for k, res in enumerate(results):
        if res is None:
            continue
        out, rate = res
        for group, lines in out[sections].items():
            for x in lines:
                key = (group, x.get("code") or "", x["name"])
                rows.setdefault(key, [0] * n)[k] += conv(x["amount"], rate)
    table = [{"group": g, "code": c, "name": nm, "values": v, "total": sum(v)} for (g, c, nm), v in sorted(rows.items())]
    totals: dict[str, list[int]] = {}
    for r in table:
        t = totals.setdefault(r["group"], [0] * n)
        for k, v in enumerate(r["values"]):
            t[k] += v
    result = {"report": report, "since": since.isoformat(), "until": until.isoformat(), "currency": parent.currency,
              "companies": heads, "rows": table, "totals": {g: {"values": v, "total": sum(v)} for g, v in totals.items()}}
    if report == "profit-and-loss":
        def g(name: str) -> list[int]:
            return totals.get(name, [0] * n)

        net = [g("income")[k] + g("other_income")[k] - g("cost_of_sales")[k] - g("expenses")[k] - g("other_expenses")[k] for k in range(n)]
        result["net_profit"] = {"values": net, "total": sum(net)}
    else:
        a, li, e = totals.get("asset", [0] * n), totals.get("liability", [0] * n), totals.get("equity", [0] * n)
        result["balanced"] = sum(a) == sum(li) + sum(e)
    return result
