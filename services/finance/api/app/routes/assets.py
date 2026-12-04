"""Fixed assets (their depreciation, month by month, and their sale or disposal) and closing the month.

Depreciation is booked for every asset in one journal per run, up to a month's end, never twice for the same month:
straight line takes (cost - residual) / life in months each month (the last month takes what rounding left); declining
takes the yearly rate of what the asset is still worth, a twelfth each month. Neither goes below the residual value.

Closing a month: a checklist (depreciation booked, bank statements reconciled, drafts, goods received not billed,
approvals waiting, the trial balance), then the books are closed up to its last day: nothing dated then can change.
"""

import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Account, Approval, BankLine, Bill, Business, FixedAsset, Invoice, Order
from ..service import account_of, audit, balances, clean, money_account, natural, post, problem, today
from ..stock import keyed
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


def month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def month_end(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, 1) - timedelta(days=1)


def next_month(d: date) -> date:
    return month_end(d) + timedelta(days=1)


def _whole(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def months_between(a: date, b: date) -> int:
    """Whole months from a's month to b's month (same month: 0)."""
    return (b.year - a.year) * 12 + b.month - a.month


def monthly(asset: FixedAsset, book_value: int, months_done: int) -> int:
    """This month's depreciation, given what the asset is worth now and how many months were booked."""
    room = max(0, book_value - asset.residual)
    if room == 0:
        return 0
    if asset.method == "declining":
        amount = _whole(Decimal(book_value) * Decimal(asset.rate) / Decimal(10000) / 12)
    else:
        left = asset.life_months - months_done
        if left <= 1:
            return room
        amount = _whole(Decimal(asset.cost - asset.residual) / Decimal(asset.life_months))
    return min(max(amount, 0), room)


def schedule(asset: FixedAsset, horizon: int = 600) -> list[dict]:
    """Month by month from the start: depreciation and what the asset is worth after it (booked or still to come)."""
    out, value, done, m = [], asset.cost, 0, month_start(asset.starts_on)
    while done < horizon:
        amount = monthly(asset, value, done)
        if amount == 0:
            break
        value -= amount
        done += 1
        out.append({"month": m.strftime("%Y-%m"), "depreciation": amount, "value": value,
                    "booked": asset.booked_until is not None and m <= asset.booked_until})
        m = next_month(m)
    return out


def asset_out(db: Session, a: FixedAsset, with_schedule: bool = False) -> dict:
    out = {"id": str(a.id), "name": a.name, "tag": a.tag, "bought_on": a.bought_on.isoformat(), "starts_on": a.starts_on.isoformat(),
           "cost": a.cost, "residual": a.residual, "life_months": a.life_months, "method": a.method, "rate": a.rate / 100,
           "depreciated": a.depreciated, "book_value": a.cost - a.depreciated, "status": a.status,
           "booked_until": a.booked_until.isoformat() if a.booked_until else None,
           "disposed_on": a.disposed_on.isoformat() if a.disposed_on else None, "disposal_amount": a.disposal_amount,
           "asset_account_id": str(a.asset_account_id), "expense_account_id": str(a.expense_account_id),
           "accumulated_account_id": str(a.accumulated_account_id)}
    if with_schedule:
        out["schedule"] = schedule(a)
    return out


def _defaults(db: Session, org_id: uuid.UUID) -> tuple[Account, Account]:
    """The depreciation expense and accumulated depreciation accounts (the starter chart's, else made)."""
    expense = db.scalar(select(Account).where(Account.org_id == org_id, Account.code == "7000", Account.type == "expense")) \
        or keyed(db, org_id, "depreciation", "Depreciation", "expense", "other_expense")
    accumulated = db.scalar(select(Account).where(Account.org_id == org_id, Account.key == "accum_dep")) \
        or db.scalar(select(Account).where(Account.org_id == org_id, Account.code == "1590", Account.type == "asset"))
    if accumulated is None:
        accumulated = keyed(db, org_id, "accum_dep", "Accumulated depreciation", "asset", "fixed_asset")
    elif accumulated.key is None:
        accumulated.key = "accum_dep"
    return expense, accumulated


@router.get("/assets")
def assets(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(FixedAsset).where(FixedAsset.org_id == person.org_id).order_by(FixedAsset.status, FixedAsset.name)).all()
    active = [a for a in rows if a.status == "active"]
    return {"assets": [asset_out(db, a) for a in rows], "cost": sum(a.cost for a in active),
            "depreciated": sum(a.depreciated for a in active), "book_value": sum(a.cost - a.depreciated for a in active)}


@router.get("/assets/{asset_id}")
def get_asset(asset_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return asset_out(db, _asset(db, person, asset_id), True)


def _asset(db: Session, person: Person, asset_id: uuid.UUID, lock: bool = False) -> FixedAsset:
    q = select(FixedAsset).where(FixedAsset.id == asset_id, FixedAsset.org_id == person.org_id)
    a = db.scalar(q.with_for_update() if lock else q)
    if a is None:
        raise problem(404, "not_found")
    return a


class AssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    tag: str | None = Field(default=None, max_length=40)
    asset_account_id: uuid.UUID
    bought_on: date
    starts_on: date | None = None  # empty: the month it was bought
    cost: int = Field(gt=0, le=10**14)
    residual: int = Field(default=0, ge=0, le=10**14)
    life_months: int = Field(gt=0, le=1200)
    method: Literal["straight", "declining"] = "straight"
    rate: float = Field(default=0, ge=0, le=100)  # declining: percent a year
    # Bought before the business used Nezal Finance: its cost and the depreciation so far, against opening balances.
    opening: bool = False
    depreciated_before: int = Field(default=0, ge=0, le=10**14)
    booked_until: date | None = None  # opening: the last month already depreciated


@router.post("/assets", status_code=201)
def add_asset(data: AssetIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """An asset in the register. Bought through a bill (or an expense) to its asset account, its cost is already in the
    books; one owned before Nezal Finance (opening) is put in the books here with what was depreciated so far."""
    account = account_of(db, person.org_id, data.asset_account_id, "asset_account_id", types=("asset",))
    if account.detail != "fixed_asset":
        raise problem(422, "not_a_fixed_asset_account", "asset_account_id")
    if data.residual >= data.cost:
        raise problem(422, "residual_too_high", "residual")
    if data.method == "declining" and data.rate <= 0:
        raise problem(422, "rate_required", "rate")
    if data.depreciated_before > data.cost - data.residual:
        raise problem(422, "too_much_depreciation", "depreciated_before")
    expense, accumulated = _defaults(db, person.org_id)
    starts = month_start(data.starts_on or data.bought_on)
    a = FixedAsset(org_id=person.org_id, name=data.name.strip(), tag=clean(data.tag), asset_account_id=account.id,
                   expense_account_id=expense.id, accumulated_account_id=accumulated.id, bought_on=data.bought_on, starts_on=starts,
                   cost=data.cost, residual=data.residual, life_months=data.life_months, method=data.method,
                   rate=int(round(data.rate * 100)), depreciated=0, status="active", created_by=who(person))
    db.add(a)
    db.flush()
    if data.opening:
        opening = db.scalar(select(Account).where(Account.org_id == person.org_id, Account.key == "opening"))
        if opening is None:
            raise problem(409, "account_missing", key="opening")
        lines = [{"account": account, "debit": data.cost, "description": a.name}, {"account": opening, "credit": data.cost}]
        if data.depreciated_before:
            lines += [{"account": opening, "debit": data.depreciated_before},
                      {"account": accumulated, "credit": data.depreciated_before, "description": f"Depreciation so far · {a.name}"}]
            a.depreciated = data.depreciated_before
            a.booked_until = month_end(data.booked_until or (starts - timedelta(days=1)))
        post(db, person.org_id, data.bought_on, f"Opening: fixed asset {a.name}", lines, who(person), "asset", a.id)
    audit(db, person.org_id, person.email, who(person), "asset.added", a.name, cost=a.cost)
    db.commit()
    return asset_out(db, a, True)


class RunIn(BaseModel):
    until: date  # depreciation up to this month's end


def depreciate(db: Session, person: Person, until: date) -> dict:
    """Every active asset's depreciation for the months not booked yet, up to until's month: one journal."""
    end = month_end(until)
    lines, total, counted = [], 0, 0
    accumulated_by: dict[uuid.UUID, int] = {}
    for a in db.scalars(select(FixedAsset).where(FixedAsset.org_id == person.org_id, FixedAsset.status == "active")
                        .with_for_update()).all():
        first = next_month(a.booked_until) if a.booked_until else month_start(a.starts_on)
        if first > end:
            continue
        done = months_between(a.starts_on, first) if a.booked_until or a.depreciated == 0 else 0
        amount, m, value = 0, first, a.cost - a.depreciated
        while m <= end:
            step = monthly(a, value, done)
            if step == 0:
                break
            amount += step
            value -= step
            done += 1
            m = next_month(m)
        a.booked_until = end
        if amount:
            a.depreciated += amount
            total += amount
            counted += 1
            lines.append({"account": db.get(Account, a.expense_account_id), "debit": amount, "description": f"Depreciation · {a.name}"})
            accumulated_by[a.accumulated_account_id] = accumulated_by.get(a.accumulated_account_id, 0) + amount
    journal = None
    if total:
        for account_id, amount in accumulated_by.items():
            lines.append({"account": db.get(Account, account_id), "credit": amount, "description": "Accumulated depreciation"})
        journal = post(db, person.org_id, end, f"Depreciation to {end:%d %b %Y}", lines, who(person), "asset")
        audit(db, person.org_id, person.email, who(person), "asset.depreciated", f"To {end:%d %b %Y}", total=total, assets=counted)
    return {"until": end.isoformat(), "total": total, "assets": counted, "journal_id": str(journal.id) if journal else None}


@router.post("/assets/depreciate")
def run_depreciation(data: RunIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    out = depreciate(db, person, data.until)
    db.commit()
    return out


class DisposeIn(BaseModel):
    date: date
    amount: int = Field(default=0, ge=0, le=10**14)  # what it was sold for (0: thrown away, given)
    account_id: uuid.UUID | None = None  # where the money went in
    reason: str = Field(min_length=2, max_length=300)


@router.post("/assets/{asset_id}/dispose")
def dispose(asset_id: uuid.UUID, data: DisposeIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Sold or thrown away: depreciation booked to the month before, then the asset and its depreciation leave the
    books; what it was sold for less what it was still worth is a gain (or a loss)."""
    a = _asset(db, person, asset_id, lock=True)
    if a.status != "active":
        raise problem(409, "already_disposed")
    if data.date < a.bought_on:
        raise problem(422, "before_bought", "date")
    before = month_start(data.date) - timedelta(days=1)
    if a.booked_until is None or a.booked_until < before:
        if before >= a.starts_on:
            depreciate_one(db, person, a, before)
    money = money_account(db, person.org_id, data.account_id, "account_id") if data.amount else None
    book = a.cost - a.depreciated
    gain = data.amount - book
    result = keyed(db, person.org_id, "disposal", "Gain or loss on disposal of assets", "income", "other_income")
    lines = [{"account": db.get(Account, a.accumulated_account_id), "debit": a.depreciated, "description": f"Depreciation · {a.name}"},
             {"account": db.get(Account, a.asset_account_id), "credit": a.cost, "description": a.name}]
    if money is not None:
        lines.append({"account": money, "debit": data.amount, "description": data.reason})
    lines.append({"account": result, "credit": gain} if gain > 0 else {"account": result, "debit": -gain})
    post(db, person.org_id, data.date, f"Disposal · {a.name}: {data.reason}"[:300], lines, who(person), "asset", a.id)
    a.status, a.disposed_on, a.disposal_amount = "disposed", data.date, data.amount
    audit(db, person.org_id, person.email, who(person), "asset.disposed", a.name, amount=data.amount, gain=gain)
    db.commit()
    return asset_out(db, a, True)


def depreciate_one(db: Session, person: Person, a: FixedAsset, until: date) -> None:
    first = next_month(a.booked_until) if a.booked_until else month_start(a.starts_on)
    done = months_between(a.starts_on, first)
    amount, m, value = 0, first, a.cost - a.depreciated
    while m <= month_end(until):
        step = monthly(a, value, done)
        if step == 0:
            break
        amount, value, done, m = amount + step, value - step, done + 1, next_month(m)
    a.booked_until = month_end(until)
    if amount:
        a.depreciated += amount
        post(db, person.org_id, month_end(until), f"Depreciation · {a.name}", [
            {"account": db.get(Account, a.expense_account_id), "debit": amount},
            {"account": db.get(Account, a.accumulated_account_id), "credit": amount}], who(person), "asset", a.id)


# ---------- closing the month ----------

@router.get("/close")
def close_check(month: str | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The checklist before closing a month (YYYY-MM; empty: last month)."""
    b = db.get(Business, person.org_id)
    if month:
        try:
            y, m = (int(x) for x in month.split("-"))
            start = date(y, m, 1)
        except ValueError:
            raise problem(422, "invalid", "month") from None
    else:
        start = month_start(month_start(today()) - timedelta(days=1))
    end = month_end(start)
    late_assets = db.scalar(select(func.count()).select_from(FixedAsset).where(
        FixedAsset.org_id == person.org_id, FixedAsset.status == "active", FixedAsset.starts_on <= end,
        (FixedAsset.booked_until.is_(None)) | (FixedAsset.booked_until < end)))
    unmatched = db.scalar(select(func.count()).select_from(BankLine).where(BankLine.org_id == person.org_id, BankLine.status == "new",
                                                                            BankLine.date <= end))
    drafts = sum(db.scalar(select(func.count()).select_from(m).where(m.org_id == person.org_id, m.status == "draft", m.date <= end))
                 for m in (Invoice, Bill))
    waiting = db.scalar(select(func.count()).select_from(Approval).where(Approval.org_id == person.org_id, Approval.status == "waiting"))
    grni = db.scalar(select(Account).where(Account.org_id == person.org_id, Account.key == "grni"))
    grni_left = natural(grni, *balances(db, person.org_id, until=end, accounts=[grni.id]).get(grni.id, (0, 0))) if grni else 0
    open_pos = db.scalar(select(func.count()).select_from(Order).where(Order.org_id == person.org_id, Order.kind == "purchase_order",
                                                                       Order.status == "received"))
    rows = balances(db, person.org_id, until=end)
    debit = sum(d for d, _c in rows.values())
    credit = sum(c for _d, c in rows.values())
    fx = None
    try:
        from .currencies import unrealised_pending

        fx = unrealised_pending(db, person.org_id, end)
    except ImportError:  # pragma: no cover
        pass
    checks = [
        {"key": "depreciation", "ok": late_assets == 0, "count": late_assets},
        {"key": "bank", "ok": unmatched == 0, "count": unmatched},
        {"key": "drafts", "ok": drafts == 0, "count": drafts},
        {"key": "approvals", "ok": waiting == 0, "count": waiting},
        {"key": "grni", "ok": grni_left == 0, "count": open_pos, "amount": grni_left},
        {"key": "balanced", "ok": debit == credit, "count": 0},
    ]
    if fx is not None:
        checks.insert(1, {"key": "fx", "ok": not fx, "count": fx})
    return {"month": start.strftime("%Y-%m"), "start": start.isoformat(), "end": end.isoformat(), "checks": checks,
            "closed_until": b.closed_until.isoformat() if b.closed_until else None,
            "closed": bool(b.closed_until and b.closed_until >= end), "ready": all(c["ok"] for c in checks if c["key"] != "grni")}


class CloseIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    action: Literal["close", "reopen"] = "close"
    depreciate: bool = True  # book the month's depreciation first


@router.post("/close")
def close_month(data: CloseIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """Close the books up to the month's last day (depreciation booked first); reopen: owners and administrators only,
    back to the end of the month before."""
    b = db.scalar(select(Business).where(Business.id == person.org_id).with_for_update())
    y, m = (int(x) for x in data.month.split("-"))
    end = month_end(date(y, m, 1))
    if data.action == "reopen":
        if person.role not in ("owner", "admin"):
            raise problem(403, "owners_only")
        b.closed_until = date(y, m, 1) - timedelta(days=1)
        audit(db, person.org_id, person.email, who(person), "books.reopened", data.month)
    else:
        if data.depreciate:
            depreciate(db, person, end)
        if b.closed_until is None or b.closed_until < end:
            b.closed_until = end
        audit(db, person.org_id, person.email, who(person), "books.closed", data.month)
    db.commit()
    return close_check(data.month, person, db)
