"""Public pages: applications and prices, asking for access, accepting an invitation."""

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import catalog, i18n, mailer
from .. import tin as tins
from ..config import get_settings
from ..db import get_db
from ..models import BUSINESS_TYPES, AccessRequest, Membership, PayrollRateSet, SalaryScale, User, utcnow
from ..security import hash_password
from ..services import find_invitation
from ..web import check_csrf, current_session, redirect, render, start_session

router = APIRouter()


@router.get("/welcome")
def landing_page(request: Request):
    """Nezal's public page (served at the main domain, e.g. nezal.com)."""
    return render(request, "landing.html", account=get_settings().public_url)


# ---------- Nezal on the home screen, from the public page (before signing in) ----------

@router.get("/landing.webmanifest")
def landing_manifest():
    """One app for all of Nezal, installed from the public page: it opens the person's applications
    (signing in first when needed). Served at the main domain."""
    from fastapi.responses import JSONResponse

    return JSONResponse({
        "name": "Nezal", "short_name": "Nezal", "id": "/start", "start_url": "/start", "scope": "/", "display": "standalone",
        "description": "HR, POS, Service Desk, Projects, Tasks and Campus in one app.",
        "background_color": "#F5F6F8", "theme_color": "#13203B",
        "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
                  {"src": "/static/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
    }, media_type="application/manifest+json")


LANDING_SW = """// Nezal installed from the public page. Opening it goes to the person's applications on the account site;
// without internet it goes there anyway, where the account site's own copy of the list opens, and each
// application opens from its own copy. The public page itself is kept too.
const CACHE = 'nezal-landing-v1';
const ACCOUNT = %(account)s;
self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(['/welcome', '/static/landing.css'])).catch(() => undefined)
    .then(() => self.skipWaiting()));
});
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (url.pathname === '/start') {
    event.respondWith(fetch(event.request).catch(() => Response.redirect(ACCOUNT + '/home?stay=1', 302)));
    return;
  }
  if (event.request.mode === 'navigate') {
    event.respondWith(fetch(event.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put('/welcome', copy)); }
      return r;
    }).catch(() => caches.match('/welcome')));
    return;
  }
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(caches.match(event.request).then((kept) => kept || fetch(event.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(event.request, copy)); }
      return r;
    })));
  }
});
"""


@router.get("/landing-sw.js")
def landing_service_worker():
    import json

    from fastapi import Response

    body = LANDING_SW % {"account": json.dumps(get_settings().public_url.rstrip("/"))}
    return Response(body, media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/start")
def start():
    """Where the installed Nezal app opens (on the account site): the person's applications."""
    return redirect("/home?stay=1")


@router.get("/applications")
def applications_page(request: Request, db: Session = Depends(get_db)):
    apps = catalog.available_applications(db)
    return render(request, "applications.html", applications=apps)


def _request_context(db: Session) -> dict:
    settings = get_settings()
    return {
        "countries": settings.countries,
        "business_types": BUSINESS_TYPES,
        "applications": catalog.available_applications(db),
    }


@router.get("/request-access")
def request_access_page(request: Request, db: Session = Depends(get_db)):
    chosen = request.query_params.get("app")
    return render(request, "request_access.html", form={"apps": [chosen] if chosen else []}, **_request_context(db))


@router.post("/request-access")
def request_access(
    request: Request,
    db: Session = Depends(get_db),
    full_name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    business_name: str = Form(""),
    tin: str = Form(""),
    business_type: str = Form(""),
    country: str = Form(""),
    apps: list[str] = Form([]),
    users: str = Form(""),
    message: str = Form(""),
    website: str = Form(""),  # hidden from people; bots fill it in
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    lang = i18n.pick_language(request)
    form = {
        "full_name": full_name.strip()[:120],
        "email": email.strip().lower(),
        "phone": phone.strip()[:32],
        "business_name": business_name.strip()[:160],
        "tin": tin.strip()[:30],
        "business_type": business_type,
        "country": country,
        "apps": apps,
        "users": users.strip(),
        "message": message.strip()[:1000],
    }
    if website:
        return render(request, "request_access.html", sent=True, **_request_context(db))

    errors: dict[str, str] = {}
    for field in ("full_name", "business_name"):
        if not form[field]:
            errors[field] = "signup.error.required"
    if business_type not in BUSINESS_TYPES:
        errors["business_type"] = "signup.error.required"
    if country not in settings.countries:
        errors["country"] = "signup.error.required"
    clean_tin, tin_error = tins.clean(tin, country)
    if tin_error:
        errors["tin"] = tin_error
    try:
        form["email"] = validate_email(form["email"], check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        errors["email"] = "signup.error.email"
    available = {a.code for a in catalog.available_applications(db)}
    chosen = [a for a in dict.fromkeys(apps) if a in available]
    if not chosen:
        errors["apps"] = "signup.error.apps"
    user_count = int(form["users"]) if form["users"].isdigit() and 0 < int(form["users"]) < 100000 else None
    if form["users"] and user_count is None:
        errors["users"] = "request.error.users"
    if errors:
        return render(request, "request_access.html", 400, form=form, errors=errors, **_request_context(db))

    # At most three requests a day from one address.
    since = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    recent = db.scalar(
        select(func.count()).select_from(AccessRequest).where(
            AccessRequest.email == form["email"], AccessRequest.created_at >= since
        )
    )
    if recent < 3:
        access = AccessRequest(
            full_name=form["full_name"],
            email=form["email"],
            phone=form["phone"] or None,
            business_name=form["business_name"],
            business_type=business_type,
            country=country,
            tin=clean_tin,
            applications=",".join(chosen),
            users=user_count,
            message=form["message"] or None,
            locale=lang,
        )
        db.add(access)
        db.commit()
        mailer.send(
            settings.sales_email,
            f"Access request: {access.business_name}",
            "\n".join(
                [
                    f"Name: {access.full_name}",
                    f"Email: {access.email}",
                    f"Phone: {access.phone or '-'}",
                    f"Business: {access.business_name} ({access.business_type}, {access.country})",
                    f"TIN: {access.tin or '-'}",
                    f"Applications: {access.applications}",
                    f"People: {access.users or '-'}",
                    f"Language: {access.locale}",
                    "",
                    access.message or "",
                    "",
                    f"Set it up: {settings.public_url}/admin/requests",
                ]
            ),
        )
        t = i18n.translator(lang)
        mailer.send(
            access.email,
            t("email.request.subject"),
            t("email.request.body", name=access.full_name, business=access.business_name),
        )
    return render(request, "request_access.html", sent=True, **_request_context(db))


@router.get("/invite")
def invite_page(request: Request, token: str = "", db: Session = Depends(get_db)):
    invitation = find_invitation(db, token)
    if invitation is None:
        return render(request, "invite.html", 400, invalid=True)
    existing = db.scalar(select(User).where(User.email == invitation.email))
    session = current_session(request, db)
    return render(
        request,
        "invite.html",
        invitation=invitation,
        token=token,
        existing=existing is not None,
        signed_in_as=session.user.email if session else None,
        min_length=get_settings().min_password_length,
    )


@router.post("/invite")
def accept_invite(
    request: Request,
    db: Session = Depends(get_db),
    token: str = Form(""),
    full_name: str = Form(""),
    password: str = Form(""),
    confirm: str = Form(""),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    invitation = find_invitation(db, token)
    if invitation is None:
        return render(request, "invite.html", 400, invalid=True)
    now = utcnow()
    existing = db.scalar(select(User).where(User.email == invitation.email))
    context = {
        "invitation": invitation,
        "token": token,
        "existing": existing is not None,
        "min_length": settings.min_password_length,
    }

    if existing is not None:
        # Someone who already has a Nezal account joins by signing in as themselves.
        session = current_session(request, db)
        if session is None or session.user_id != existing.id:
            context["signed_in_as"] = session.user.email if session else None
            return render(request, "invite.html", 403, error="invite.wrong_user", **context)
        user = existing
        response = redirect("/home")
    else:
        error = None
        if not full_name.strip():
            error = "signup.error.required"
        elif len(password) < settings.min_password_length:
            error = "signup.error.password"
        elif password != confirm:
            error = "reset.mismatch"
        if error:
            return render(request, "invite.html", 400, error=error, full_name=full_name, **context)
        user = User(
            email=invitation.email,
            full_name=full_name.strip()[:120],
            password_hash=hash_password(password),
            locale=i18n.pick_language(request),
            # Opening the emailed link proves the address.
            email_verified_at=now,
        )
        db.add(user)
        db.flush()
        response = redirect("/home")
        start_session(db, response, user.id, invitation.organization_id, False, request.headers.get("user-agent"))

    already = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id, Membership.organization_id == invitation.organization_id
        )
    )
    if already is None:
        db.add(Membership(user_id=user.id, organization_id=invitation.organization_id, role=invitation.role,
                          applications=invitation.applications))
    invitation.accepted_at = now
    if existing is not None:
        session = current_session(request, db)
        session.organization_id = invitation.organization_id
    db.commit()
    return response


@router.get("/api/payroll-rates")
def payroll_rates(country: str = "RW", db: Session = Depends(get_db)):
    """Payroll rates by start date, for Nezal HR. Public figures from tax law; nothing private here."""
    sets = db.scalars(select(PayrollRateSet).where(PayrollRateSet.country == country.upper()[:2])
                      .order_by(PayrollRateSet.starts_on)).all()
    return {"country": country.upper()[:2], "sets": [r.as_dict() for r in sets]}


@router.get("/api/salary-scales")
def salary_scales(country: str = "RW", db: Session = Depends(get_db)):
    """The salary scales of a country (levels and their index, the index value), for Nezal HR."""
    rows = db.scalars(select(SalaryScale).where(SalaryScale.country == country.upper()[:2]).order_by(SalaryScale.name)).all()
    return {"country": country.upper()[:2], "scales": [s.as_dict() for s in rows]}
