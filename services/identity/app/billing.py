"""Monthly billing: one invoice per company, reminders, a grace period, and locking.

The timeline for a company whose payment is due on day D (end of its trial or paid month):

    D - 5 days   the invoice is issued and emailed to the owners
    D            still unpaid: an "overdue" email; access continues during the grace period
    D + 5 days   still unpaid: the company is locked (no application opens) and told so
    any time     a super admin confirms the payment: the invoice is paid, the lock is lifted,
                 trials become paid, and the next payment is due a month after D

run_billing() applies this and is safe to run as often as you like: every step happens once.
It runs every hour (the identity-billing service), and from the admin area with "Run billing now".
"""

import calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import groupby
from zoneinfo import ZoneInfo

from sqlalchemy import func, literal, select
from sqlalchemy.orm import Session

from . import i18n, mailer
from .config import get_settings
from .models import Invitation, Invoice, InvoiceLine, Membership, Organization, PricePlan, User, utcnow
from .services import audit

LIVE = ("trial", "active", "past_due")


# ---------- dates (due dates end at midnight in Nezal's time zone) ----------

def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().admin_timezone)


def end_of_day(day: date) -> datetime:
    return datetime.combine(day, time(23, 59, 59), tzinfo=_tz())


def local_date(moment: datetime) -> date:
    return moment.astimezone(_tz()).date()


def add_month(moment: datetime) -> datetime:
    """The same day next month (or the month's last day), still at the end of the day."""
    day = local_date(moment)
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return end_of_day(date(year, month, min(day.day, calendar.monthrange(year, month)[1])))


def show_date(moment: datetime | None) -> str:
    return local_date(moment).strftime("%d/%m/%Y") if moment else ""


def money(amount: int, currency: str) -> str:
    return f"{amount:,} {currency}"


# ---------- what a company owes ----------

@dataclass
class Charge:
    application_code: str
    description: str
    users: int
    amount: int
    currency: str


def plan_for(db: Session, subscription) -> PricePlan | None:
    """The subscription's own plan, else the application's first public plan, else its first plan."""
    if subscription.price_plan is not None:
        return subscription.price_plan
    plans = db.scalars(
        select(PricePlan)
        .where(PricePlan.application_code == subscription.application_code)
        .order_by(PricePlan.is_public.desc(), PricePlan.position, PricePlan.created_at)
    ).all()
    return plans[0] if plans else None


def accounts_for(org: Organization, code: str) -> int:
    """How many of the company's people may open this application: owners open every one, everyone opens the
    self-service ones (Nezal HR, for their own information). Students are never billed."""
    return sum(1 for m in org.staff if m.allows(code))


def charges_for(db: Session, org: Organization, start: datetime | None = None) -> list[Charge]:
    """One line per application the company has, priced for the number of people who may open it, for the month
    starting at start (the company's due date). Unpriced apps, and apps still in the free trial an owner started, are
    left out."""
    start = start or org.billing_due_at
    result = []
    for sub in sorted(org.subscriptions, key=lambda s: s.application_code):
        if sub.status not in LIVE:
            continue
        if sub.free_until is not None and start is not None and sub.free_until > start:
            continue
        plan = plan_for(db, sub)
        if plan is None:
            continue
        users = max(accounts_for(org, sub.application_code), 1)
        amount = plan.price_for(users)
        if amount is None:
            continue
        note = ""
        if plan.period == "year":
            amount, note = round(amount / 12), " (yearly price / 12)"
        result.append(Charge(sub.application_code, f"{sub.application.name} · {plan.name} · {users} users{note}",
                             users, amount, plan.currency))
    return result


def estimate(db: Session, org: Organization) -> dict:
    """What the company can expect to pay each month, application by application, for the people who may open each
    one today (the team page shows it). Trials started by an owner are free until they end; unpriced apps are free."""
    rows, totals = [], {}
    for sub in sorted(org.subscriptions, key=lambda s: s.application.name if s.application else s.application_code):
        if sub.status not in LIVE:
            continue
        users = accounts_for(org, sub.application_code)
        plan = plan_for(db, sub)
        amount = plan.price_for(max(users, 1)) if plan is not None else None
        yearly = plan is not None and plan.period == "year" and amount is not None
        if yearly:
            amount = round(amount / 12)
        free_until = sub.free_until if sub.free_until is not None and sub.free_until > utcnow() else None
        row = {"code": sub.application_code, "name": sub.application.name if sub.application else sub.application_code,
               "users": users, "amount": amount, "currency": plan.currency if plan is not None else None,
               "plan": plan.name if plan is not None else None, "per_business": plan is not None and plan.model == "per_business",
               "yearly": yearly, "free_until": show_date(free_until) if free_until else None,
               "per_user": round(amount / max(users, 1)) if amount and plan is not None and plan.model != "per_business" else None}
        rows.append(row)
        if amount and not free_until:
            totals[row["currency"]] = totals.get(row["currency"], 0) + amount
    return {"rows": rows, "totals": [{"currency": c, "amount": a, "text": money(a, c)} for c, a in sorted(totals.items())],
            "people": len(org.staff)}


# ---------- who hears about it ----------

def recipients(db: Session, org: Organization) -> list[tuple[str, str, str]]:
    """(email, name, language) of the owners; the invited owner if nobody has joined yet."""
    owners = db.execute(
        select(User.email, User.full_name, User.locale)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.organization_id == org.id, Membership.role == "owner", User.is_active.is_(True))
    ).all()
    if owners:
        return [tuple(row) for row in owners]
    invited = db.execute(
        select(Invitation.email, Invitation.full_name, literal("en"))
        .where(Invitation.organization_id == org.id, Invitation.role == "owner", Invitation.revoked_at.is_(None))
        .order_by(Invitation.created_at.desc())
        .limit(1)
    ).all()
    return [tuple(row) for row in invited]


def _tell(db: Session, org: Organization, key: str, **values) -> None:
    settings = get_settings()
    for email, name, locale in recipients(db, org):
        t = i18n.translator(locale or "en")
        extra = {"invoice_line": t("email.invoice_link", url=values["invoice_url"])} if "invoice_url" in values else {}
        mailer.send(
            email,
            t(f"email.{key}.subject", org=org.name, **values),
            t(f"email.{key}.body", name=name, org=org.name, pay=settings.payment_instructions,
              link=f"{settings.public_url}/home", grace=settings.grace_days, **values, **extra),
        )


def _invoice_values(invoice: Invoice) -> dict:
    settings = get_settings()
    return {
        "number": invoice.number,
        "invoice_url": f"{settings.public_url}/invoices/{invoice.id}",
        "total": money(invoice.total, invoice.currency),
        "due": show_date(invoice.due_at),
        "lock": show_date(invoice.lock_at(settings.grace_days)),
        "start": show_date(invoice.period_start),
        "end": show_date(invoice.period_end),
        "lines": "\n".join(f"- {line.description}: {money(line.amount, invoice.currency)}" for line in invoice.lines),
    }


# ---------- the steps ----------

def _next_number(db: Session, now: datetime) -> str:
    prefix = f"NZ-{local_date(now).year}-"
    count = db.scalar(select(func.count()).select_from(Invoice).where(Invoice.number.like(prefix + "%")))
    return f"{prefix}{count + 1:05d}"


def to_books(db: Session, invoice: Invoice, kind: str) -> None:
    """For Nezal's own books (its company's Nezal Finance): a subscription invoice issued, paid or voided."""
    from . import events

    platform = db.scalar(select(Organization).where(Organization.slug == get_settings().platform_slug))
    org = invoice.organization or db.get(Organization, invoice.organization_id)
    if platform is None or org is None or platform.id == org.id:
        return
    events.record(db, f"identity.invoice.{kind}", platform.id, invoice_id=invoice.id, number=invoice.number, client=org.name,
                  client_slug=org.slug, client_tin=org.tin, client_email=org.email, client_address=org.billing_address,
                  currency=invoice.currency, total=invoice.total, issued_at=invoice.issued_at, due_at=invoice.due_at,
                  paid_at=invoice.paid_at, reference=invoice.paid_reference,
                  lines=[{"description": x.description, "amount": x.amount} for x in invoice.lines])


def issue_invoices(db: Session, org: Organization, now: datetime | None = None) -> list[Invoice]:
    """Invoice the company for the month starting at its due date (one invoice per currency)."""
    now = now or utcnow()
    start = org.billing_due_at
    if start is None:
        return []
    already = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.organization_id == org.id, Invoice.period_start == start, Invoice.status != "void"
        )
    )
    if already:
        return []
    charges = charges_for(db, org, start)
    invoices = []
    for currency, group in groupby(sorted(charges, key=lambda c: c.currency), key=lambda c: c.currency):
        group = list(group)
        invoice = Invoice(
            number=_next_number(db, now), organization_id=org.id, period_start=start, period_end=add_month(start),
            due_at=start, currency=currency, total=sum(c.amount for c in group), status="open", issued_at=now,
        )
        invoice.lines = [
            InvoiceLine(application_code=c.application_code, description=c.description[:200], users=c.users,
                        amount=c.amount, position=i)
            for i, c in enumerate(group)
        ]
        db.add(invoice)
        db.flush()
        audit(db, None, "invoice.issue", org.slug, number=invoice.number, total=invoice.total, currency=currency)
        _tell(db, org, "invoice", **_invoice_values(invoice))
        to_books(db, invoice, "issued")
        invoices.append(invoice)
    return invoices


def run_billing(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Apply every step that is due. Returns how many of each happened."""
    settings = get_settings()
    now = now or utcnow()
    done = {"issued": 0, "overdue": 0, "locked": 0}

    # 1. Invoices go out a few days before payment is due, counted in whole days:
    #    due on the 10th with 5 days before = sent on the 5th.
    soon = end_of_day(local_date(now) + timedelta(days=settings.invoice_days_before))
    for org in db.scalars(
        select(Organization).where(Organization.billing_due_at.is_not(None), Organization.billing_due_at <= soon,
                                   Organization.status == "active")
    ):
        done["issued"] += len(issue_invoices(db, org, now))

    open_invoices = db.scalars(select(Invoice).where(Invoice.status == "open", Invoice.due_at <= now)).all()

    # 2. On the due date, an overdue reminder; access continues during the grace period.
    for invoice in open_invoices:
        if invoice.overdue_notice_at is None:
            invoice.overdue_notice_at = now
            for sub in invoice.organization.subscriptions:
                if sub.status in ("trial", "active"):
                    sub.status = "past_due"
            audit(db, None, "invoice.overdue", invoice.organization.slug, number=invoice.number)
            _tell(db, invoice.organization, "overdue", **_invoice_values(invoice))
            done["overdue"] += 1

    # 3. After the grace period, the company is locked until payment is confirmed.
    for invoice in open_invoices:
        org = invoice.organization
        if invoice.lock_at(settings.grace_days) <= now and org.locked_at is None and org.status == "active":
            org.locked_at = now
            audit(db, None, "company.lock", org.slug, number=invoice.number)
            _tell(db, org, "locked", **_invoice_values(invoice))
            done["locked"] += 1

    db.commit()
    return done


def mark_paid(db: Session, invoice: Invoice, by: User | None, reference: str, paid_on: date | None = None) -> None:
    """A super admin confirms the payment: unlock, end trials, and move the due date a month on."""
    now = utcnow()
    org = invoice.organization
    invoice.status = "paid"
    invoice.paid_at = end_of_day(paid_on) if paid_on and paid_on != local_date(now) else now
    invoice.paid_reference = reference.strip()[:120] or None
    invoice.confirmed_by_id = by.id if by else None
    db.flush()

    still_open = db.scalars(select(Invoice).where(Invoice.organization_id == org.id, Invoice.status == "open")).all()
    if not any(i.period_start == invoice.period_start for i in still_open):
        if org.billing_due_at is None or org.billing_due_at < invoice.period_end:
            org.billing_due_at = invoice.period_end
    if not any(i.due_at <= now for i in still_open):
        org.locked_at = None
        for sub in org.subscriptions:
            if sub.status in ("trial", "past_due"):
                sub.status = "active"
    audit(db, by, "invoice.paid", org.slug, number=invoice.number, reference=invoice.paid_reference)
    to_books(db, invoice, "paid")
    _tell(db, org, "paid", next=show_date(org.billing_due_at), **_invoice_values(invoice))


def void_invoice(db: Session, invoice: Invoice, by: User | None) -> None:
    """Cancel a wrong invoice. The next billing run issues a corrected one if payment is still due."""
    invoice.status = "void"
    org = invoice.organization
    still_late = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.organization_id == org.id, Invoice.status == "open", Invoice.due_at <= utcnow(),
            Invoice.id != invoice.id,
        )
    )
    if not still_late:
        org.locked_at = None
    audit(db, by, "invoice.void", org.slug, number=invoice.number)
    to_books(db, invoice, "voided")
