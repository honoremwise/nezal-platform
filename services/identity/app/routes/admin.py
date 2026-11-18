"""The Nezal super admin area: access requests, companies, their applications, prices and the audit log."""

import uuid
from datetime import date, datetime, timedelta, timezone

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import billing, catalog
from ..config import get_settings
from ..db import get_db
from ..models import (
    BUSINESS_TYPES,
    PRICING_MODELS,
    SUBSCRIPTION_STATUSES,
    AccessRequest,
    Application,
    AuditLog,
    Invitation,
    Invoice,
    Membership,
    Organization,
    PricePlan,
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
    "team.remove": "Someone was removed from {target}",
    "team.revoke": "An invitation was cancelled in {target}",
    "application.save": "Application {target} was updated",
    "request.status": "Access request from {target} was updated",
    "admin.make": "{target} became a super admin",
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
        people = max(len(org.members), 1)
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
            "people": len(newest.members),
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
    new_requests = db.scalars(
        select(AccessRequest).where(AccessRequest.status == "new").order_by(AccessRequest.created_at.desc()).limit(5)
    ).all()
    return _page(
        request, db, "dashboard.html", admin=session.user, counts=counts, greeting=greeting, today=local,
        first_name=session.user.full_name.split()[0] if session.user.full_name else "", requests=new_requests,
        revenue=revenue, by_app=by_app, quiet=quiet, trials=trials, newest=newest_info, activity=activity, now=now,
        tz=local.tzinfo,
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

    org = Organization(name=form["name"], slug=form["slug"], business_type=form["business_type"], country=form["country"])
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
        invoices=invoices, charges=billing.charges_for(db, org), settings=get_settings(),
        **_company_form_context(db),
    )


@router.post("/companies/{company_id}/billing")
def company_billing(
    request: Request, company_id: uuid.UUID, db: Session = Depends(get_db), due_on: str = Form(""),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    session = _admin(request, db)
    org = _company(db, company_id)
    try:
        org.billing_due_at = _end_of_day(due_on)
    except ValueError:
        raise HTTPException(status_code=400)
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
