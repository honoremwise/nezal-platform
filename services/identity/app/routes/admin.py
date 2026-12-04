"""The Nezal super admin area: access requests, companies, their applications, prices and the audit log."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import billing, catalog
from .. import tin as tins
from .. import invoice_design as design_rules
from ..config import get_settings
from ..db import get_db
from .oidc import app_url
from ..models import (
    BUSINESS_TYPES,
    PRICING_MODELS,
    SUBSCRIPTION_STATUSES,
    AccessRequest,
    Application,
    AuditLog,
    Invitation,
    Invoice,
    InvoiceDesign,
    Membership,
    Organization,
    PayrollRateSet,
    PricePlan,
    SalaryScale,
    ScaleLevel,
    Subscription,
    User,
    UserSession,
    utcnow,
)
from ..services import audit, invite, parse_tiers
from ..web import check_csrf, current_session, redirect, render

router = APIRouter(prefix="/admin")


def _admin(request: Request, db: Session) -> UserSession:
    session = current_session(request, db)
    if session is None:
        raise HTTPException(status_code=303, headers={"Location": "/login?next=" + request.url.path})
    if not session.user.is_platform_admin:
        # Do not reveal that the admin area exists.
        raise HTTPException(status_code=404)
    return session


def _page(request: Request, db: Session, name: str, status_code: int = 200, **context):
    admin = context.pop("admin")
    waiting = db.scalar(select(func.count()).select_from(AccessRequest).where(AccessRequest.status == "new"))
    overdue = db.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.status == "open", Invoice.due_at <= utcnow())
    )
    initials = "".join(part[0] for part in admin.full_name.split()[:2]).upper() or "N"
    return render(request, f"admin/{name}", status_code, admin=admin, waiting=waiting, overdue=overdue,
                  initials=initials, show_date=billing.show_date, money=billing.money,
                  local_date=billing.local_date, **context)


ACTIVITY = {
    "company.create": "Company {target} was created",
    "company.suspend": "Company {target} was suspended",
    "company.restore": "Company {target} was restored",
    "subscription.save": "Applications changed for {target}",
    "invitation.send": "Invitation sent for {target}",
    "plan.save": "Prices updated for {target}",
    "plan.delete": "A price plan was removed from {target}",
    "invoice.issue": "Invoice sent to {target}",
    "invoice.overdue": "Invoice overdue for {target}",
    "invoice.paid": "Payment confirmed for {target}",
    "invoice.void": "An invoice was cancelled for {target}",
    "company.lock": "Company {target} was locked for an unpaid invoice",
    "billing.due": "Payment due date changed for {target}",
    "team.invite": "An owner invited someone to {target}",
    "team.role": "A role was changed in {target}",
    "team.timezone": "The time zone of {target} was changed",
    "team.remove": "Someone was removed from {target}",
    "team.revoke": "An invitation was cancelled in {target}",
    "application.save": "Application {target} was updated",
    "request.status": "Access request from {target} was updated",
    "admin.make": "{target} became a super admin",
    "payroll_rates.save": "Payroll rates from {target} were saved",
    "payroll_rates.delete": "Payroll rates from {target} were removed",
    "salary_scale.save": "Salary scale {target} was saved",
    "invoice_design.save": "The invoice design was changed by {target}",
}


def _local_now():
    from zoneinfo import ZoneInfo

    return utcnow().astimezone(ZoneInfo(get_settings().admin_timezone))


def _monthly_revenue(orgs) -> dict[str, int]:
    """Paid subscriptions only, priced by the plan for the business's number of people; yearly plans / 12."""
    totals: dict[str, int] = {}
    for org in orgs:
        if org.status != "active":
            continue
        people = max(len(org.staff), 1)
        for sub_ in org.subscriptions:
            plan = sub_.price_plan
            if sub_.status != "active" or not sub_.is_current() or plan is None:
                continue
            amount = plan.price_for(people)
            if amount is None:
                continue
            if plan.period == "year":
                amount = round(amount / 12)
            totals[plan.currency] = totals.get(plan.currency, 0) + amount
    return totals


def _end_of_day(value: str) -> datetime | None:
    """A date from a form, as the end of that day in Nezal's time zone."""
    if not value:
        return None
    return billing.end_of_day(date.fromisoformat(value))


# ---------- dashboard and requests ----------

@router.get("")
def dashboard(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    now = utcnow()
    local = _local_now()
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    greeting = "Good morning" if local.hour < 12 else "Good afternoon" if local.hour < 17 else "Good evening"

    orgs = db.scalars(select(Organization).order_by(Organization.created_at.desc())).all()
    live = [s for o in orgs if o.status == "active" for s in o.subscriptions if s.is_current(now)]
    applications = db.scalars(select(Application).order_by(Application.name)).all()
    by_app = []
    for app in applications:
        count = sum(1 for s in live if s.application_code == app.code)
        if count or app.available:
            by_app.append({"name": app.name, "count": count, "share": round(100 * count / len(live)) if live else 0})
    quiet = [a.name.replace("Nezal ", "") for a in applications if not a.available and not any(
        s.application_code == a.code for s in live)]

    # Trials end when the company's first payment is due (or on an application's own end date).
    trial_rows = []
    for org in orgs:
        on_trial = [s for s in live if s.organization_id == org.id and s.status == "trial"]
        ends = min((s.ends_at or org.billing_due_at for s in on_trial if s.ends_at or org.billing_due_at), default=None)
        if on_trial and ends is not None:
            trial_rows.append({"organization": org, "ends_at": ends,
                               "application": {"name": ", ".join(s.application.name for s in on_trial)}})
    trials = sorted(trial_rows, key=lambda row: row["ends_at"])[:5]
    newest = orgs[0] if orgs else None
    newest_info = None
    if newest is not None:
        current = [s for s in newest.subscriptions if s.is_current(now)]
        trial_ends = [s.ends_at or newest.billing_due_at for s in current
                      if s.status == "trial" and (s.ends_at or newest.billing_due_at)]
        newest_info = {
            "org": newest,
            "apps": [s.application_code for s in current],
            "people": len(newest.staff),
            "trial_days": max((min(trial_ends) - now).days, 0) if trial_ends else None,
        }

    activity = []
    for row in db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(6)):
        activity.append({"text": ACTIVITY.get(row.action, row.action + " · {target}").format(target=row.target),
                         "when": row.created_at, "kind": row.action.split(".")[0]})

    counts = {
        "requests": db.scalar(select(func.count()).select_from(AccessRequest).where(AccessRequest.status == "new")),
        "requests_today": db.scalar(select(func.count()).select_from(AccessRequest).where(AccessRequest.created_at >= midnight)),
        "companies": len(orgs),
        "suspended": sum(1 for o in orgs if o.status == "suspended"),
        "live": len(live),
        "trials": sum(1 for s in live if s.status == "trial"),
        "people": db.scalar(select(func.count()).select_from(User)),
    }
    revenue = _monthly_revenue(orgs)
    # What client companies still owe Nezal, and where Nezal's own books are kept (its company's Nezal Finance).
    unpaid: dict[str, int] = {}
    open_invoices = db.scalars(select(Invoice).where(Invoice.status == "open")).all()
    for inv in open_invoices:
        unpaid[inv.currency] = unpaid.get(inv.currency, 0) + inv.total
    owed = {"amounts": unpaid, "count": len(open_invoices), "late": sum(1 for inv in open_invoices if inv.due_at <= now)}
    platform = db.scalar(select(Organization).where(Organization.slug == get_settings().platform_slug))
    books = app_url("finance", platform.slug) if platform is not None and "finance" in platform.current_applications() else None
    new_requests = db.scalars(
        select(AccessRequest).where(AccessRequest.status == "new").order_by(AccessRequest.created_at.desc()).limit(5)
    ).all()
    return _page(
        request, db, "dashboard.html", admin=session.user, counts=counts, greeting=greeting, today=local,
        first_name=session.user.full_name.split()[0] if session.user.full_name else "", requests=new_requests,
        revenue=revenue, by_app=by_app, quiet=quiet, trials=trials, newest=newest_info, activity=activity, now=now,
        tz=local.tzinfo, app_url=app_url, owed=owed, books=books,
    )


@router.get("/people")
def people_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    people = db.scalars(select(User).order_by(User.created_at.desc()).limit(500)).all()
    return _page(request, db, "people.html", admin=session.user, people=people)


@router.get("/search")
def search_page(request: Request, q: str = "", db: Session = Depends(get_db)):
    session = _admin(request, db)
    term = q.strip()
    results = {"companies": [], "people": [], "requests": []}
    if len(term) >= 2:
        like = f"%{term.lower()}%"
        results["companies"] = db.scalars(
            select(Organization).where(func.lower(Organization.name).like(like) | Organization.slug.like(like)).limit(20)
        ).all()
        results["people"] = db.scalars(
            select(User).where(func.lower(User.full_name).like(like) | User.email.like(like)).limit(20)
        ).all()
        results["requests"] = db.scalars(
            select(AccessRequest).where(
                func.lower(AccessRequest.business_name).like(like) | AccessRequest.email.like(like)
            ).order_by(AccessRequest.created_at.desc()).limit(20)
        ).all()
    return _page(request, db, "search.html", admin=session.user, q=term, results=results)


@router.get("/requests")
def requests_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    rows = db.scalars(select(AccessRequest).order_by(AccessRequest.created_at.desc()).limit(200)).all()
    return _page(request, db, "requests.html", admin=session.user, requests=rows)


@router.post("/requests/{request_id}/status")
def request_status(
    request: Request, request_id: uuid.UUID, db: Session = Depends(get_db), status: str = Form(""), csrf: str = Form("")
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    access = db.get(AccessRequest, request_id)
    if access is None or status not in ("new", "declined", "set_up"):
        raise HTTPException(status_code=404)
    access.status = status
    audit(db, session.user, "request.status", access.business_name, status=status)
    db.commit()
    return redirect("/admin/requests")


# ---------- companies ----------

@router.get("/companies")
def companies_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    companies = db.scalars(select(Organization).order_by(Organization.created_at.desc())).all()
    return _page(request, db, "companies.html", admin=session.user, companies=companies)


def _company_form_context(db: Session) -> dict:
    return {
        "business_types": BUSINESS_TYPES,
        "countries": get_settings().countries,
        "applications": db.scalars(select(Application).order_by(Application.name)).all(),
        "statuses": SUBSCRIPTION_STATUSES,
        "base_domain": get_settings().base_domain,
    }


@router.get("/companies/new")
def new_company_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    form = {"apps": [], "status": "trial"}
    request_id = request.query_params.get("request")
    if request_id:
        try:
            access = db.get(AccessRequest, uuid.UUID(request_id))
        except ValueError:
            access = None
        if access:
            form.update(
                request_id=str(access.id),
                name=access.business_name,
                slug=catalog.slugify(access.business_name),
                business_type=access.business_type,
                country=access.country,
                tin=access.tin or "",
                owner_name=access.full_name,
                owner_email=access.email,
                apps=access.applications.split(","),
                locale=access.locale,
            )
    return _page(request, db, "company_new.html", admin=session.user, form=form, errors={}, **_company_form_context(db))


@router.post("/companies")
async def create_company(request: Request, db: Session = Depends(get_db)):
    data = await request.form()
    check_csrf(request, data.get("csrf", ""))
    session = _admin(request, db)
    settings = get_settings()
    form = {
        "name": (data.get("name") or "").strip()[:160],
        "slug": (data.get("slug") or "").strip().lower(),
        "business_type": data.get("business_type", ""),
        "country": data.get("country", ""),
        "tin": (data.get("tin") or "").strip()[:30],
        "owner_name": (data.get("owner_name") or "").strip()[:120],
        "owner_email": (data.get("owner_email") or "").strip().lower(),
        "apps": data.getlist("apps"),
        "status": data.get("status", "trial"),
        "ends_at": data.get("ends_at", ""),
        "request_id": data.get("request_id", ""),
        "locale": data.get("locale", "en"),
    }
    errors: dict[str, str] = {}
    if not form["name"]:
        errors["name"] = "Required."
    if not catalog.valid_slug(form["slug"]):
        errors["slug"] = "3 to 32 lower-case letters, digits or hyphens; not a reserved word."
    elif db.scalar(select(Organization.id).where(Organization.slug == form["slug"])):
        errors["slug"] = "Another company already uses this short name."
    if form["business_type"] not in BUSINESS_TYPES:
        errors["business_type"] = "Required."
    if form["country"] not in settings.countries:
        errors["country"] = "Required."
    clean_tin, tin_error = tins.clean(form["tin"], form["country"])
    if tin_error:
        errors["tin"] = "Rwanda: the company's 9-digit TIN from RRA." if tin_error == "signup.error.tin" else "Required: the company's TIN from RRA."
    if not form["owner_name"]:
        errors["owner_name"] = "Required."
    try:
        form["owner_email"] = validate_email(form["owner_email"], check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        errors["owner_email"] = "Enter a valid email address."
    known_apps = {a.code for a in db.scalars(select(Application))}
    apps = [a for a in dict.fromkeys(form["apps"]) if a in known_apps]
    if not apps:
        errors["apps"] = "Choose at least one application."
    if form["status"] not in SUBSCRIPTION_STATUSES or form["status"] == "cancelled":
        errors["status"] = "Choose trial or active."
    try:
        ends_at = _end_of_day(form["ends_at"])
    except ValueError:
        errors["ends_at"] = "Use a date."
        ends_at = None
    if errors:
        return _page(
            request, db, "company_new.html", 400, admin=session.user, form=form, errors=errors,
            **_company_form_context(db),
        )

    org = Organization(name=form["name"], slug=form["slug"], business_type=form["business_type"], country=form["country"],
                       tin=clean_tin)
    db.add(org)
    db.flush()
    # Billing decides access from here on: the first payment is due when the trial (or first month) ends.
    if ends_at is None:
        today = billing.local_date(utcnow())
        ends_at = (billing.end_of_day(today + timedelta(days=settings.trial_days)) if form["status"] == "trial"
                   else billing.add_month(billing.end_of_day(today)))
    org.billing_due_at = ends_at
    for code in apps:
        db.add(Subscription(organization_id=org.id, application_code=code, status=form["status"]))
    invite(db, org, form["owner_email"], form["owner_name"], "owner", session.user, locale=form["locale"] or "en")
    if form["request_id"]:
        try:
            access = db.get(AccessRequest, uuid.UUID(form["request_id"]))
        except ValueError:
            access = None
        if access:
            access.status = "set_up"
    audit(db, session.user, "company.create", org.slug, apps=apps, status=form["status"], owner=form["owner_email"])
    db.commit()
    return redirect(f"/admin/companies/{org.id}?notice=created")


def _company(db: Session, company_id: uuid.UUID) -> Organization:
    org = db.get(Organization, company_id)
    if org is None:
        raise HTTPException(status_code=404)
    return org


@router.get("/companies/{company_id}")
def company_page(request: Request, company_id: uuid.UUID, db: Session = Depends(get_db)):
    session = _admin(request, db)
    org = _company(db, company_id)
    members = db.scalars(select(Membership).where(Membership.organization_id == org.id)).all()
    invitations = db.scalars(
        select(Invitation).where(Invitation.organization_id == org.id).order_by(Invitation.created_at.desc())
    ).all()
    plans = db.scalars(select(PricePlan).order_by(PricePlan.application_code, PricePlan.position)).all()
    history = db.scalars(
        select(AuditLog).where(AuditLog.target == org.slug).order_by(AuditLog.created_at.desc()).limit(30)
    ).all()
    invoices = db.scalars(
        select(Invoice).where(Invoice.organization_id == org.id).order_by(Invoice.period_start.desc(), Invoice.number)
    ).all()
    return _page(
        request, db, "company.html", admin=session.user, org=org, members=members, invitations=invitations,
        plans=plans, history=history, notice=request.query_params.get("notice"), now=utcnow(),
        invoices=invoices, charges=billing.charges_for(db, org), settings=get_settings(), zones=_zones(),
        **_company_form_context(db),
    )


@router.post("/companies/{company_id}/billing")
def company_billing(
    request: Request, company_id: uuid.UUID, db: Session = Depends(get_db), due_on: str = Form(""),
    tin: str = Form(""), billing_address: str = Form(""), timezone: str = Form(""), csrf: str = Form(""),
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    org = _company(db, company_id)
    try:
        org.billing_due_at = _end_of_day(due_on)
    except ValueError:
        raise HTTPException(status_code=400)
    clean_tin, tin_error = tins.clean(tin, org.country, required=False)
    if tin_error:
        raise HTTPException(status_code=400, detail="Rwanda: a TIN has 9 digits.")
    org.tin = clean_tin
    org.billing_address = billing_address.strip()[:300] or None
    if timezone:
        from .. import calendar as cal

        if timezone not in cal.ZONES:
            raise HTTPException(status_code=400)
        org.timezone = timezone
    audit(db, session.user, "billing.due", org.slug, due_on=due_on or None)
    db.commit()
    return redirect(f"/admin/companies/{org.id}?notice=billing")


# ---------- invoices ----------

INVOICE_VIEWS = {"open": "Open", "overdue": "Overdue", "paid": "Paid", "all": "All"}


@router.get("/invoices")
def invoices_page(request: Request, show: str = "open", db: Session = Depends(get_db)):
    session = _admin(request, db)
    show = show if show in INVOICE_VIEWS else "open"
    query = select(Invoice).order_by(Invoice.due_at.desc(), Invoice.number.desc()).limit(300)
    if show == "open":
        query = query.where(Invoice.status == "open")
    elif show == "overdue":
        query = query.where(Invoice.status == "open", Invoice.due_at <= utcnow())
    elif show == "paid":
        query = query.where(Invoice.status == "paid")
    return _page(request, db, "invoices.html", admin=session.user, invoices=db.scalars(query).all(), show=show,
                 views=INVOICE_VIEWS, now=utcnow(), grace=get_settings().grace_days,
                 notice=request.query_params.get("notice"), done=request.query_params)


def _invoice(db: Session, invoice_id: uuid.UUID) -> Invoice:
    invoice = db.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=404)
    return invoice


@router.get("/invoices/{invoice_id}")
def invoice_page(request: Request, invoice_id: uuid.UUID, db: Session = Depends(get_db)):
    session = _admin(request, db)
    invoice = _invoice(db, invoice_id)
    confirmed_by = db.get(User, invoice.confirmed_by_id) if invoice.confirmed_by_id else None
    return _page(request, db, "invoice.html", admin=session.user, invoice=invoice, now=utcnow(),
                 grace=get_settings().grace_days, today=billing.local_date(utcnow()).isoformat(),
                 confirmed_by=confirmed_by, notice=request.query_params.get("notice"))


@router.post("/invoices/{invoice_id}/paid")
def invoice_paid(
    request: Request, invoice_id: uuid.UUID, db: Session = Depends(get_db), reference: str = Form(""),
    paid_on: str = Form(""), csrf: str = Form(""),
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    invoice = _invoice(db, invoice_id)
    if invoice.status != "open":
        raise HTTPException(status_code=400, detail="Only an open invoice can be marked as paid.")
    try:
        day = date.fromisoformat(paid_on) if paid_on else None
    except ValueError:
        raise HTTPException(status_code=400)
    billing.mark_paid(db, invoice, session.user, reference, day)
    db.commit()
    return redirect(f"/admin/invoices/{invoice.id}?notice=paid")


@router.post("/invoices/{invoice_id}/void")
def invoice_void(request: Request, invoice_id: uuid.UUID, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = _admin(request, db)
    invoice = _invoice(db, invoice_id)
    if invoice.status != "open":
        raise HTTPException(status_code=400, detail="Only an open invoice can be cancelled.")
    billing.void_invoice(db, invoice, session.user)
    db.commit()
    return redirect(f"/admin/invoices/{invoice.id}?notice=void")


@router.post("/billing/run")
def billing_run(request: Request, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    _admin(request, db)
    done = billing.run_billing(db)
    return redirect(f"/admin/invoices?notice=run&issued={done['issued']}&overdue={done['overdue']}&locked={done['locked']}")


@router.post("/companies/{company_id}/subscriptions")
def save_subscription(
    request: Request,
    company_id: uuid.UUID,
    db: Session = Depends(get_db),
    application_code: str = Form(""),
    status: str = Form("trial"),
    price_plan_id: str = Form(""),
    ends_at: str = Form(""),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    org = _company(db, company_id)
    if db.get(Application, application_code) is None or status not in SUBSCRIPTION_STATUSES:
        raise HTTPException(status_code=400)
    plan = None
    if price_plan_id:
        try:
            plan = db.get(PricePlan, uuid.UUID(price_plan_id))
        except ValueError:
            plan = None
        if plan is None or plan.application_code != application_code:
            raise HTTPException(status_code=400)
    try:
        end = _end_of_day(ends_at)
    except ValueError:
        raise HTTPException(status_code=400)
    sub = db.scalar(
        select(Subscription).where(
            Subscription.organization_id == org.id, Subscription.application_code == application_code
        )
    )
    if sub is None:
        sub = Subscription(organization_id=org.id, application_code=application_code)
        db.add(sub)
    sub.status, sub.ends_at, sub.price_plan_id = status, end, plan.id if plan else None
    sub.plan = plan.name[:30] if plan else sub.plan or "standard"
    audit(db, session.user, "subscription.save", org.slug, app=application_code, status=status, ends_at=ends_at,
          plan=plan.name if plan else None)
    db.commit()
    return redirect(f"/admin/companies/{org.id}?notice=saved")


@router.post("/companies/{company_id}/status")
def company_status(
    request: Request, company_id: uuid.UUID, db: Session = Depends(get_db), status: str = Form(""), csrf: str = Form("")
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    org = _company(db, company_id)
    if status not in ("active", "suspended"):
        raise HTTPException(status_code=400)
    org.status = status
    audit(db, session.user, f"company.{'suspend' if status == 'suspended' else 'restore'}", org.slug)
    db.commit()
    return redirect(f"/admin/companies/{org.id}?notice={status}")


@router.post("/companies/{company_id}/invite")
def company_invite(
    request: Request,
    company_id: uuid.UUID,
    db: Session = Depends(get_db),
    email: str = Form(""),
    full_name: str = Form(""),
    role: str = Form("owner"),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    org = _company(db, company_id)
    try:
        address = validate_email(email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if role not in ("owner", "admin", "member") or not full_name.strip():
        raise HTTPException(status_code=400)
    invite(db, org, address, full_name.strip()[:120], role, session.user)
    audit(db, session.user, "invitation.send", org.slug, email=address, role=role)
    db.commit()
    return redirect(f"/admin/companies/{org.id}?notice=invited")


# ---------- applications and prices ----------

@router.get("/applications")
def applications_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    apps = db.scalars(select(Application).order_by(Application.name)).all()
    return _page(request, db, "applications.html", admin=session.user, applications=apps,
                 notice=request.query_params.get("notice"))


@router.post("/applications/{code}")
def save_application(
    request: Request,
    code: str,
    db: Session = Depends(get_db),
    available: str | None = Form(None),
    description: str = Form(""),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    app = db.get(Application, code)
    if app is None:
        raise HTTPException(status_code=404)
    app.available = available == "on"
    app.description = description.strip()[:300] or None
    audit(db, session.user, "application.save", code, available=app.available)
    db.commit()
    return redirect("/admin/applications?notice=saved")


def _plan_rows(plan: PricePlan | None) -> list[dict]:
    rows = [{"min": t.min_users, "max": t.max_users or "", "amount": t.amount} for t in (plan.tiers if plan else [])]
    while len(rows) < 6:
        rows.append({"min": "", "max": "", "amount": ""})
    return rows


@router.get("/applications/{code}/plans/new")
def new_plan_page(request: Request, code: str, db: Session = Depends(get_db)):
    session = _admin(request, db)
    app = db.get(Application, code)
    if app is None:
        raise HTTPException(status_code=404)
    form = {"name": "Standard", "model": "per_business", "currency": "RWF", "period": "month", "is_public": True}
    return _page(request, db, "plan_form.html", admin=session.user, app=app, plan=None, form=form,
                 rows=_plan_rows(None), models=PRICING_MODELS)


@router.get("/plans/{plan_id}")
def edit_plan_page(request: Request, plan_id: uuid.UUID, db: Session = Depends(get_db)):
    session = _admin(request, db)
    plan = db.get(PricePlan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404)
    form = {"name": plan.name, "model": plan.model, "currency": plan.currency, "period": plan.period,
            "is_public": plan.is_public, "position": plan.position}
    return _page(request, db, "plan_form.html", admin=session.user, app=plan.application, plan=plan, form=form,
                 rows=_plan_rows(plan), models=PRICING_MODELS)


@router.post("/plans")
async def save_plan(request: Request, db: Session = Depends(get_db)):
    data = await request.form()
    check_csrf(request, data.get("csrf", ""))
    session = _admin(request, db)
    plan = None
    if data.get("plan_id"):
        try:
            plan = db.get(PricePlan, uuid.UUID(data["plan_id"]))
        except ValueError:
            plan = None
        if plan is None:
            raise HTTPException(status_code=404)
        app = plan.application
    else:
        app = db.get(Application, data.get("application_code", ""))
        if app is None:
            raise HTTPException(status_code=404)

    form = {
        "name": (data.get("name") or "").strip()[:60],
        "model": data.get("model", ""),
        "currency": (data.get("currency") or "RWF").strip().upper()[:3],
        "period": data.get("period", "month"),
        "is_public": data.get("is_public") == "on",
        "position": int(data["position"]) if (data.get("position") or "").isdigit() else 0,
    }
    raw_rows = [(data.get(f"min_{i}", ""), data.get(f"max_{i}", ""), data.get(f"amount_{i}", "")) for i in range(6)]
    error = None
    if not form["name"]:
        error = "Give the plan a name."
    elif form["model"] not in PRICING_MODELS:
        error = "Choose how the price works."
    elif form["period"] not in ("month", "year"):
        error = "Choose month or year."
    elif len(form["currency"]) != 3 or not form["currency"].isalpha():
        error = "Currency is a 3-letter code, like RWF."
    tiers = []
    if error is None:
        tiers, error = parse_tiers(form["model"], raw_rows)
    if error:
        rows = [{"min": a, "max": b, "amount": c} for a, b, c in raw_rows]
        return _page(request, db, "plan_form.html", 400, admin=session.user, app=app, plan=plan, form=form,
                     rows=rows, models=PRICING_MODELS, error=error)

    if plan is None:
        plan = PricePlan(application_code=app.code)
        db.add(plan)
    plan.name, plan.model, plan.currency = form["name"], form["model"], form["currency"]
    plan.period, plan.is_public, plan.position = form["period"], form["is_public"], form["position"]
    plan.tiers.clear()
    db.flush()
    plan.tiers.extend(tiers)
    audit(db, session.user, "plan.save", app.code, plan=plan.name, model=plan.model,
          prices=[(t.min_users, t.max_users, t.amount) for t in tiers], public=plan.is_public)
    db.commit()
    return redirect("/admin/applications?notice=plan_saved")


@router.post("/plans/{plan_id}/delete")
def delete_plan(request: Request, plan_id: uuid.UUID, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = _admin(request, db)
    plan = db.get(PricePlan, plan_id)
    if plan is None:
        raise HTTPException(status_code=404)
    audit(db, session.user, "plan.delete", plan.application_code, plan=plan.name)
    db.delete(plan)
    db.commit()
    return redirect("/admin/applications?notice=plan_deleted")


@router.get("/audit")
def audit_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)).all()
    actors = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.actor_id for r in rows if r.actor_id})))}
    return _page(request, db, "audit.html", admin=session.user, rows=rows, actors=actors)


# ---------- payroll rates (PAYE and RSSB), read by Nezal HR ----------

RATE_FIELDS = [("pension_ee", "Pension, employee"), ("pension_er", "Pension, business"),
               ("maternity_ee", "Maternity, employee"), ("maternity_er", "Maternity, business"),
               ("hazards", "Occupational hazards, business"), ("cbhi", "CBHI, employee (of net pay)")]
BAND_ROWS = 6


def percent(fraction: str) -> str:
    """'0.06' -> '6', '0.003' -> '0.3'"""
    value = (Decimal(fraction) * 100).normalize()
    return format(value, "f")


def fraction(text: str) -> str | None:
    """'6' or '6%' -> '0.06'; None when it is not a percentage from 0 to 100."""
    try:
        value = Decimal((text or "").strip().rstrip("%").replace(",", "."))
    except InvalidOperation:
        return None
    if not value.is_finite() or value < 0 or value > 100:
        return None
    return format((value / 100).normalize(), "f")


def _rate_form(rates: PayrollRateSet | None) -> dict:
    if rates is None:
        latest = None
    else:
        latest = rates
    form = {"starts_on": rates.starts_on.isoformat() if rates else "", "note": (latest.note if latest else "") or ""}
    for key, _ in RATE_FIELDS:
        form[key] = percent(getattr(latest, key)) if latest else ""
    bands = [{"limit": "" if upper is None else upper, "rate": percent(rate)} for upper, rate in (latest.paye_bands if latest else [])]
    while len(bands) < BAND_ROWS:
        bands.append({"limit": "", "rate": ""})
    form["bands"] = bands
    return form


def _rates_page(request, db, session, form, editing=None, error=None, status_code=200):
    sets = db.scalars(select(PayrollRateSet).where(PayrollRateSet.country == "RW").order_by(PayrollRateSet.starts_on)).all()
    today = billing.local_date(utcnow())
    current = None
    for r in sets:
        if r.starts_on <= today:
            current = r
    return _page(request, db, "payroll_rates.html", status_code, admin=session.user, sets=sets, current=current,
                 form=form, editing=editing, error=error, fields=RATE_FIELDS, percent=percent,
                 notice=request.query_params.get("notice"))


@router.get("/payroll-rates")
def payroll_rates_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    latest = db.scalar(select(PayrollRateSet).where(PayrollRateSet.country == "RW").order_by(PayrollRateSet.starts_on.desc()).limit(1))
    form = _rate_form(latest)
    form["starts_on"] = ""
    return _rates_page(request, db, session, form)


@router.get("/payroll-rates/{rate_id}")
def edit_payroll_rates_page(request: Request, rate_id: uuid.UUID, db: Session = Depends(get_db)):
    session = _admin(request, db)
    rates = db.get(PayrollRateSet, rate_id)
    if rates is None:
        raise HTTPException(status_code=404)
    return _rates_page(request, db, session, _rate_form(rates), editing=rates)


@router.post("/payroll-rates")
async def save_payroll_rates(request: Request, db: Session = Depends(get_db)):
    data = await request.form()
    check_csrf(request, data.get("csrf", ""))
    session = _admin(request, db)
    editing = None
    if data.get("rate_id"):
        try:
            editing = db.get(PayrollRateSet, uuid.UUID(data["rate_id"]))
        except ValueError:
            editing = None
        if editing is None:
            raise HTTPException(status_code=404)

    form = {"starts_on": (data.get("starts_on") or "").strip(), "note": (data.get("note") or "").strip()[:300]}
    for key, _ in RATE_FIELDS:
        form[key] = (data.get(key) or "").strip()
    form["bands"] = [{"limit": (data.get(f"limit_{i}") or "").strip(), "rate": (data.get(f"rate_{i}") or "").strip()}
                     for i in range(BAND_ROWS)]

    error, starts_on, values, bands = None, None, {}, []
    try:
        starts_on = date.fromisoformat(form["starts_on"])
        if starts_on.day != 1:
            error = "Rates start on the first day of a month."
    except ValueError:
        error = "Choose the date these rates start."
    for key, label in RATE_FIELDS:
        values[key] = fraction(form[key])
        if error is None and values[key] is None:
            error = f"{label}: write a percentage from 0 to 100."
    rows = [b for b in form["bands"] if b["limit"] or b["rate"]]
    previous = 0
    for i, row in enumerate(rows):
        if error:
            break
        rate = fraction(row["rate"])
        last = i == len(rows) - 1
        if rate is None:
            error = f"PAYE band {i + 1}: write a percentage from 0 to 100."
        elif last and row["limit"]:
            error = "Leave the last PAYE band without an upper limit (it covers everything above)."
        elif not last and not row["limit"].replace(",", "").isdigit():
            error = f"PAYE band {i + 1}: write its upper limit in RWF a month."
        elif not last and int(row["limit"].replace(",", "")) <= previous:
            error = "PAYE band limits must go up from one band to the next."
        else:
            upper = None if last else int(row["limit"].replace(",", ""))
            bands.append([upper, rate])
            previous = upper or previous
    if error is None and not bands:
        error = "Add at least one PAYE band."
    if error is None:
        clash = db.scalar(select(PayrollRateSet.id).where(PayrollRateSet.country == "RW", PayrollRateSet.starts_on == starts_on))
        if clash and (editing is None or clash != editing.id):
            error = "Rates already start on that date: edit them instead."
    if error:
        return _rates_page(request, db, session, form, editing=editing, error=error, status_code=400)

    rates = editing or PayrollRateSet(country="RW")
    if editing is None:
        db.add(rates)
    rates.starts_on, rates.paye_bands, rates.note, rates.updated_by = starts_on, bands, form["note"] or None, session.user.full_name
    for key, _ in RATE_FIELDS:
        setattr(rates, key, values[key])
    audit(db, session.user, "payroll_rates.save", starts_on.isoformat(), paye_bands=bands, **values)
    db.commit()
    return redirect("/admin/payroll-rates?notice=saved")


@router.post("/payroll-rates/{rate_id}/delete")
def delete_payroll_rates(request: Request, rate_id: uuid.UUID, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = _admin(request, db)
    rates = db.get(PayrollRateSet, rate_id)
    if rates is None:
        raise HTTPException(status_code=404)
    page = "/admin/payroll-rates" if rates.country == "RW" else "/admin/payroll-rates-us"
    if db.scalar(select(func.count()).select_from(PayrollRateSet).where(PayrollRateSet.country == rates.country)) <= 1:
        return redirect(f"{page}?notice=keep_one")
    audit(db, session.user, "payroll_rates.delete", f"{rates.country} {rates.starts_on.isoformat()}")
    db.delete(rates)
    db.commit()
    return redirect(f"{page}?notice=deleted")


# ---------- US payroll rules ----------

US_FIELDS = [("ss_rate", "Social Security rate, each side (%)", "pct"), ("ss_wage_base", "Social Security wage base ($ a year)", "usd"),
             ("medicare_rate", "Medicare rate, each side (%)", "pct"),
             ("addl_medicare_rate", "Additional Medicare, employee (%)", "pct"),
             ("addl_medicare_threshold", "Additional Medicare from wages over ($ a year)", "usd"),
             ("futa_rate", "FUTA, employer, after the state credit (%)", "pct"), ("futa_wage_base", "FUTA wage base ($ a year)", "usd"),
             ("line_1g_married", "Worksheet 1A line 1g, married filing jointly ($)", "usd"),
             ("line_1g_other", "Worksheet 1A line 1g, other filing statuses ($)", "usd")]
US_TABLES = [("standard", "married", "Standard withholding - married filing jointly"),
             ("standard", "single", "Standard withholding - single or married filing separately"),
             ("standard", "head", "Standard withholding - head of household"),
             ("step2", "married", "W-4 Step 2 checkbox - married filing jointly"),
             ("step2", "single", "W-4 Step 2 checkbox - single or married filing separately"),
             ("step2", "head", "W-4 Step 2 checkbox - head of household")]


def _us_form(rates: PayrollRateSet | None) -> dict:
    rules = (rates.rules if rates else None) or {}
    form = {"starts_on": rates.starts_on.isoformat() if rates else "", "note": (rates.note if rates else "") or ""}
    for key, _, kind in US_FIELDS:
        if key.startswith("line_1g_"):
            value = (rules.get("line_1g") or {}).get(key.removeprefix("line_1g_"))
        else:
            value = rules.get(key)
        form[key] = "" if value is None else (percent(value) if kind == "pct" else str(value))
    for schedule, status, _ in US_TABLES:
        rows = ((rules.get("brackets") or {}).get(schedule) or {}).get(status) or []
        form[f"{schedule}_{status}"] = "\n".join(f"{over} {percent(rate)}" for over, rate in rows)
    return form


def _us_page(request, db, session, form, editing=None, error=None, status_code=200):
    sets = db.scalars(select(PayrollRateSet).where(PayrollRateSet.country == "US").order_by(PayrollRateSet.starts_on)).all()
    today = billing.local_date(utcnow())
    current = None
    for r in sets:
        if r.starts_on <= today:
            current = r
    return _page(request, db, "payroll_rates_us.html", status_code, admin=session.user, sets=sets, current=current,
                 form=form, editing=editing, error=error, fields=US_FIELDS, tables=US_TABLES, percent=percent,
                 notice=request.query_params.get("notice"))


@router.get("/payroll-rates-us")
def us_rates_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    latest = db.scalar(select(PayrollRateSet).where(PayrollRateSet.country == "US").order_by(PayrollRateSet.starts_on.desc()).limit(1))
    form = _us_form(latest)
    form["starts_on"] = ""
    return _us_page(request, db, session, form)


@router.get("/payroll-rates-us/{rate_id}")
def edit_us_rates_page(request: Request, rate_id: uuid.UUID, db: Session = Depends(get_db)):
    session = _admin(request, db)
    rates = db.get(PayrollRateSet, rate_id)
    if rates is None or rates.country != "US":
        raise HTTPException(status_code=404)
    return _us_page(request, db, session, _us_form(rates), editing=rates)


def _brackets(text: str) -> list | None:
    """'19300 10' per line -> [[19300, '0.1']]; starts at 0 and goes up, or None."""
    rows, previous = [], -1
    for line in (text or "").replace(",", "").splitlines():
        parts = line.replace("$", "").replace("%", "").split()
        if not parts:
            continue
        if len(parts) != 2 or not parts[0].isdigit():
            return None
        rate = fraction(parts[1])
        over = int(parts[0])
        if rate is None or over <= previous:
            return None
        rows.append([over, rate])
        previous = over
    return rows if rows and rows[0][0] == 0 else None


@router.post("/payroll-rates-us")
async def save_us_rates(request: Request, db: Session = Depends(get_db)):
    data = await request.form()
    check_csrf(request, data.get("csrf", ""))
    session = _admin(request, db)
    editing = None
    if data.get("rate_id"):
        try:
            editing = db.get(PayrollRateSet, uuid.UUID(data["rate_id"]))
        except ValueError:
            editing = None
        if editing is None or editing.country != "US":
            raise HTTPException(status_code=404)
    form = {"starts_on": (data.get("starts_on") or "").strip(), "note": (data.get("note") or "").strip()[:300]}
    for key, _, _ in US_FIELDS:
        form[key] = (data.get(key) or "").strip()
    for schedule, status, _ in US_TABLES:
        form[f"{schedule}_{status}"] = data.get(f"{schedule}_{status}") or ""

    error, starts_on, rules = None, None, {"line_1g": {}, "brackets": {"standard": {}, "step2": {}}}
    try:
        starts_on = date.fromisoformat(form["starts_on"])
        if starts_on.day != 1:
            error = "Rules start on the first day of a month."
    except ValueError:
        error = "Choose the date these rules start."
    for key, label, kind in US_FIELDS:
        if error:
            break
        if kind == "pct":
            value = fraction(form[key])
        else:
            text = form[key].replace(",", "").replace("$", "")
            value = int(text) if text.isdigit() else None
        if value is None:
            error = f"{label}: write a {'percentage from 0 to 100' if kind == 'pct' else 'whole number of dollars'}."
        elif key.startswith("line_1g_"):
            rules["line_1g"][key.removeprefix("line_1g_")] = value
        else:
            rules[key] = value
    for schedule, status, label in US_TABLES:
        if error:
            break
        rows = _brackets(form[f"{schedule}_{status}"])
        if rows is None:
            error = f"{label}: one line per bracket, 'wage over' then rate, starting at 0 and going up (e.g. '19300 10')."
        else:
            rules["brackets"][schedule][status] = rows
    if error is None:
        clash = db.scalar(select(PayrollRateSet.id).where(PayrollRateSet.country == "US", PayrollRateSet.starts_on == starts_on))
        if clash and (editing is None or clash != editing.id):
            error = "Rules already start on that date: edit them instead."
    if error:
        return _us_page(request, db, session, form, editing=editing, error=error, status_code=400)
    rates = editing or PayrollRateSet(country="US", paye_bands=[], pension_ee="0", pension_er="0", maternity_ee="0",
                                      maternity_er="0", hazards="0", cbhi="0")
    if editing is None:
        db.add(rates)
    rates.starts_on, rates.rules, rates.note, rates.updated_by = starts_on, rules, form["note"] or None, session.user.full_name
    audit(db, session.user, "payroll_rates.save", f"US {starts_on.isoformat()}", rules=rules)
    db.commit()
    return redirect("/admin/payroll-rates-us?notice=saved")


# ---------- salary scales (levels and indexes), picked by HR for positions ----------

SCALE_COUNTRIES = {"RW": ("Rwanda", "RWF", 0), "US": ("United States", "USD", 2)}


def _scale_form(scale: SalaryScale | None) -> dict:
    return {"name": scale.name if scale else "", "country": scale.country if scale else "RW",
            "is_active": scale.is_active if scale else True, "note": (scale.note or "") if scale else "",
            "levels": "\n".join(f"{lv.level} {lv.index}" for lv in scale.levels) if scale else ""}


def _scales_page(request, db, session, form, editing=None, error=None, status_code=200):
    scales = db.scalars(select(SalaryScale).order_by(SalaryScale.country, SalaryScale.name)).all()
    return _page(request, db, "salary_scales.html", status_code, admin=session.user, scales=scales, form=form,
                 editing=editing, error=error, countries=SCALE_COUNTRIES, notice=request.query_params.get("notice"))


@router.get("/salary-scales")
def salary_scales_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    return _scales_page(request, db, session, _scale_form(None))


@router.get("/salary-scales/{scale_id}")
def edit_salary_scale_page(request: Request, scale_id: uuid.UUID, db: Session = Depends(get_db)):
    session = _admin(request, db)
    scale = db.get(SalaryScale, scale_id)
    if scale is None:
        raise HTTPException(status_code=404)
    return _scales_page(request, db, session, _scale_form(scale), editing=scale)


def _levels(text: str) -> list[tuple[str, int]] | None:
    """'3.VI 2096' per line (a tab or a comma works too) -> [('3.VI', 2096)]; None when a line is wrong."""
    rows, seen = [], set()
    for line in (text or "").splitlines():
        parts = line.replace("\t", " ").replace(",", " ").split()
        if not parts:
            continue
        if len(parts) != 2 or not parts[1].isdigit() or int(parts[1]) <= 0 or len(parts[0]) > 20:
            return None
        if parts[0].lower() in seen:
            return None
        seen.add(parts[0].lower())
        rows.append((parts[0], int(parts[1])))
    return rows or None


@router.post("/salary-scales")
async def save_salary_scale(request: Request, db: Session = Depends(get_db)):
    data = await request.form()
    check_csrf(request, data.get("csrf", ""))
    session = _admin(request, db)
    editing = None
    if data.get("scale_id"):
        try:
            editing = db.get(SalaryScale, uuid.UUID(data["scale_id"]))
        except ValueError:
            editing = None
        if editing is None:
            raise HTTPException(status_code=404)
    form = {"name": (data.get("name") or "").strip()[:120], "country": data.get("country") or "RW",
            "is_active": data.get("is_active") == "on",
            "note": (data.get("note") or "").strip()[:300], "levels": data.get("levels") or ""}
    error, levels = None, None
    if not form["name"]:
        error = "Give the scale a name."
    elif form["country"] not in SCALE_COUNTRIES:
        error = "Choose a country."
    else:
        levels = _levels(form["levels"])
        if levels is None:
            error = "Levels: one per line, the level then its index (e.g. '3.VI 2096'), each level once."
    if error is None:
        clash = db.scalar(select(SalaryScale.id).where(SalaryScale.country == form["country"], SalaryScale.name == form["name"]))
        if clash and (editing is None or clash != editing.id):
            error = "There is already a scale with this name for this country."
    if error:
        return _scales_page(request, db, session, form, editing=editing, error=error, status_code=400)
    scale = editing or SalaryScale()
    if editing is None:
        db.add(scale)
    scale.name, scale.country, scale.index_value = form["name"], form["country"], None  # index values are not used
    scale.is_active, scale.note, scale.updated_by = form["is_active"], form["note"] or None, session.user.full_name
    have = {lv.level: lv for lv in scale.levels}
    keep = {name for name, _ in levels}
    for name, lv in have.items():
        if name not in keep:
            scale.levels.remove(lv)
    for i, (name, index) in enumerate(levels):
        lv = have.get(name)
        if lv is None:
            lv = ScaleLevel(level=name)
            scale.levels.append(lv)
        lv.index, lv.position = index, i
    audit(db, session.user, "salary_scale.save", f"{form['country']} {form['name']}", levels=len(levels))
    db.commit()
    return redirect("/admin/salary-scales?notice=saved")


# ---------- how Nezal's invoices look ----------

def _design_page(request: Request, db: Session, session: UserSession, design: dict, error: str | None = None,
                 status_code: int = 200):
    latest = db.scalar(select(Invoice).order_by(Invoice.issued_at.desc()).limit(1))
    return _page(request, db, "invoice_design.html", status_code, admin=session.user, design=design, error=error,
                 logo=design_rules.logo_url(db), latest=latest, sections=design_rules.SECTION_NAMES,
                 always=design_rules.ALWAYS, details=design_rules.DETAIL_NAMES, papers=design_rules.PAPERS,
                 fonts=design_rules.FONTS, sizes=design_rules.SIZES, aligns=design_rules.ALIGNS,
                 logo_places=design_rules.LOGO_PLACES, notice=request.query_params.get("notice"))


@router.get("/invoice-design")
def invoice_design_page(request: Request, db: Session = Depends(get_db)):
    session = _admin(request, db)
    return _design_page(request, db, session, design_rules.current(db))


@router.get("/invoice-design/preview")
def invoice_design_preview(request: Request, db: Session = Depends(get_db)):
    """The invoice as the form stands now (not saved), on the latest invoice or a sample."""
    _admin(request, db)
    try:
        design = design_rules.from_form(request.query_params).model_dump() if "paper" in request.query_params \
            else design_rules.current(db)
    except ValueError:
        design = design_rules.current(db)
    latest = db.scalar(select(Invoice).order_by(Invoice.issued_at.desc()).limit(1))
    inv = design_rules.view(db, latest) if latest is not None else design_rules.sample()
    return render(request, "invoice_print.html", design=design, inv=inv, logo=design_rules.logo_url(db), preview=True,
                  back="/admin/invoice-design")


@router.post("/invoice-design")
async def save_invoice_design(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    check_csrf(request, str(form.get("csrf", "")))
    session = _admin(request, db)
    try:
        design = design_rules.from_form(form)
    except ValueError as exc:
        fields = {"accent": "The colour", "title": "The title", "seller": "Nezal's details", "notes": "The notes",
                  "bank": "How to pay", "footer_text": "The closing line"}
        message = f"{fields.get(str(exc), 'A choice')} is not valid (check its length)."
        return _design_page(request, db, session, design_rules.current(db), error=message, status_code=422)
    design_rules.save(db, design, session.user)
    audit(db, session.user, "invoice_design.save", session.user.email)
    db.commit()
    return redirect("/admin/invoice-design?notice=saved")


@router.post("/invoice-design/reset")
def reset_invoice_design(request: Request, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = _admin(request, db)
    saved = design_rules.row(db)
    if saved is not None:
        saved.design, saved.updated_by_id = {}, session.user.id
    audit(db, session.user, "invoice_design.save", session.user.email, reset=True)
    db.commit()
    return redirect("/admin/invoice-design?notice=reset")


@router.post("/invoice-design/logo")
async def upload_invoice_logo(request: Request, db: Session = Depends(get_db), logo: UploadFile = File(...),
                              csrf: str = Form("")):
    check_csrf(request, csrf)
    session = _admin(request, db)
    data = await logo.read(design_rules.LOGO_MAX + 1)
    kind = design_rules.logo_type(data) if data else None
    if not data or len(data) > design_rules.LOGO_MAX or kind is None:
        return _design_page(request, db, session, design_rules.current(db), status_code=422,
                            error="Use a PNG, JPEG or WebP picture of 300 KB or less for the logo.")
    saved = design_rules.row(db)
    if saved is None:
        saved = InvoiceDesign(id=1, design={}, logo_version=0)
        db.add(saved)
    saved.logo, saved.logo_type, saved.logo_version = data, kind, (saved.logo_version or 0) + 1
    saved.updated_by_id = session.user.id
    audit(db, session.user, "invoice_design.save", session.user.email, logo=True)
    db.commit()
    return redirect("/admin/invoice-design?notice=logo")


@router.post("/invoice-design/logo/remove")
def remove_invoice_logo(request: Request, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = _admin(request, db)
    saved = design_rules.row(db)
    if saved is not None:
        saved.logo, saved.logo_type, saved.logo_version = None, None, (saved.logo_version or 0) + 1
    audit(db, session.user, "invoice_design.save", session.user.email, logo=False)
    db.commit()
    return redirect("/admin/invoice-design?notice=logo_removed")


def _zones() -> list[str]:
    from .. import calendar as cal

    return cal.ZONES
