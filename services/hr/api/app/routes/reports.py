"""Pay trends: what payroll cost month by month, where the money went, average and median pay, headcount,
cost by department and how salaries spread. Approved payrolls only (drafts can still change)."""

import statistics
import uuid
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import PayGroup, PayrollRun
from .api import problem, tenant_db
from .payroll import decimals, default_group

router = APIRouter(prefix="/api")
INCOME_TAX = ("paye", "federal_income_tax")  # the rest of "tax" lines are social security contributions


def _parts(s) -> dict:
    """One payslip split into where its cost goes: net pay, income tax, employee contributions, other deductions
    (loans, advances...), employer contributions. The parts add up to the cost to the business."""
    tax = sum(line["amount"] or 0 for line in s.lines or [] if line["code"] in INCOME_TAX)
    employee = max(s.taxes_ee - tax, 0)
    other = max(s.gross - s.net - tax - employee, 0)
    employer = max(s.employer_cost - s.gross, 0)
    return {"net": s.net, "income_tax": tax, "employee_contributions": employee, "other_deductions": other,
            "employer_contributions": employer}


def _bands(values: list[int], unit: int) -> list[dict]:
    """Salaries grouped in round bands (about 6 to 10 of them)."""
    if not values:
        return []
    top = max(values)
    for step in (50_000, 100_000, 200_000, 250_000, 500_000, 1_000_000, 2_000_000, 5_000_000):
        width = step * unit
        if top / width <= 10:
            break
    count = int(top // width) + 1
    out = [{"from": i * width, "to": (i + 1) * width, "people": 0} for i in range(count)]
    for v in values:
        out[min(int(v // width), count - 1)]["people"] += 1
    return out


@router.get("/reports/pay-trends")
def pay_trends(pay_group_id: uuid.UUID | None = None, months: int = 12, unit: str | None = None,
               person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if not person.can("read_pay"):
        raise problem(403, "forbidden")
    g = db.get(PayGroup, pay_group_id) if pay_group_id else default_group(db, person.org_id)
    if g is None or g.org_id != person.org_id:
        raise problem(404, "not_found", "pay_group_id")
    months = min(max(months, 3), 60)
    runs = db.scalars(select(PayrollRun).where(PayrollRun.pay_group_id == g.id, PayrollRun.status != "draft")
                      .order_by(PayrollRun.period_start.desc()).limit(months)).all()[::-1]
    places = decimals(g)
    units: set[str] = set()
    rows = []
    for run in runs:
        slips = [s for s in run.slips]
        units.update(s.unit for s in slips if s.unit)
        if unit:
            slips = [s for s in slips if (s.unit or "") == unit]
        grosses = sorted(s.gross for s in slips)
        parts = {k: 0 for k in ("net", "income_tax", "employee_contributions", "other_deductions", "employer_contributions")}
        for s in slips:
            for k, v in _parts(s).items():
                parts[k] += v
        rows.append({"month": run.period_start.strftime("%Y-%m"), "period_start": run.period_start.isoformat(),
                     "people": len(slips), "gross": sum(grosses), "net": sum(s.net for s in slips),
                     "basic": sum(s.basic for s in slips), "employer_cost": sum(s.employer_cost for s in slips),
                     "average_gross": round(statistics.fmean(grosses)) if grosses else 0,
                     "median_gross": round(statistics.median(grosses)) if grosses else 0, "parts": parts})
    last = runs[-1] if runs else None
    before = runs[-2] if len(runs) > 1 else None

    def by_unit(run) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for s in run.slips if run else []:
            name = s.unit or ""
            row = out.setdefault(name, {"unit": s.unit, "people": 0, "gross": 0, "employer_cost": 0})
            row["people"] += 1
            row["gross"] += s.gross
            row["employer_cost"] += s.employer_cost
        return out
    now, prev = by_unit(last), by_unit(before)
    departments = sorted(({**row, "previous_cost": prev.get(k, {}).get("employer_cost")} for k, row in now.items()),
                         key=lambda r: -r["employer_cost"])
    latest_slips = [s for s in (last.slips if last else []) if not unit or (s.unit or "") == unit]
    return {"pay_group": {"id": str(g.id), "name": g.name}, "currency": g.currency, "decimals": places,
            "months": rows, "units": sorted(units), "departments": departments,
            "bands": _bands([s.gross for s in latest_slips], 10 ** places),
            "latest": rows[-1]["month"] if rows else None, "as_of": date.today().isoformat()}
