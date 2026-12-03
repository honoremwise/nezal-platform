"""Sign-in, sign-up, emailed codes, password reset and choosing a business."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import billing, i18n, mailer, totp
from ..config import get_settings
from ..db import get_db
from .. import catalog
from ..models import (
    Application,
    Invoice,
    Subscription,
    LoginChallenge,
    PasswordReset,
    User,
    UserSession,
    utcnow,
)
from ..services import audit
from ..security import hash_password, hash_secret, new_code, new_token, same, sign, unsign, verify_password
from .oidc import app_url
from ..web import (
    PENDING_COOKIE,
    SESSION_COOKIE,
    TRUSTED_COOKIE,
    check_csrf,
    current_session,
    mask_email,
    redirect,
    render,
    safe_next,
    set_cookie,
    start_session,
)

router = APIRouter()

NOTICES = {"password_changed", "signed_out", "expired", "too_many", "resent"}


def _notice(request: Request) -> str | None:
    value = request.query_params.get("notice")
    return value if value in NOTICES else None


def _normal_email(value: str) -> str:
    return value.strip().lower()


# ---------- emailed codes ----------

def _issue_code(db: Session, user: User, remember: bool) -> LoginChallenge:
    settings = get_settings()
    code = new_code()
    challenge = LoginChallenge(
        user_id=user.id,
        code_hash=hash_secret(code),
        remember=remember,
        expires_at=utcnow() + timedelta(minutes=settings.code_minutes),
    )
    db.add(challenge)
    db.commit()
    t = i18n.translator(user.locale)
    mailer.send(
        user.email,
        t("email.code.subject", code=code),
        t("email.code.body", name=user.full_name, code=code, minutes=settings.code_minutes),
    )
    return challenge


def _issue_app_challenge(db: Session, user: User, remember: bool) -> LoginChallenge:
    """The second step for someone with an authenticator app: nothing is sent; they type the app's code."""
    challenge = LoginChallenge(
        user_id=user.id,
        code_hash=hash_secret(new_token()),  # no emailed code can match
        method="app",
        remember=remember,
        expires_at=utcnow() + timedelta(minutes=get_settings().code_minutes),
    )
    db.add(challenge)
    db.commit()
    return challenge


def _second_step(db: Session, user: User, remember: bool) -> LoginChallenge:
    if user.totp_added_at and user.totp_secret and user.email_verified_at:
        return _issue_app_challenge(db, user, remember)
    return _issue_code(db, user, remember=remember)


def _verify_page(request: Request, user: User, challenge: LoginChallenge, status_code: int = 200, **context):
    return render(request, "verify.html", status_code, masked=mask_email(user.email), method=challenge.method,
                  has_app=bool(user.totp_added_at), **context)


def _to_verify(challenge: LoginChallenge, notice: str | None = None, next_url: str | None = None):
    response = redirect("/verify" + (f"?notice={notice}" if notice else ""))
    set_cookie(
        response,
        PENDING_COOKIE,
        sign("pending", {"cid": str(challenge.id), "next": next_url or ""}),
        max_age=get_settings().code_minutes * 60,
    )
    return response


def _pending(request: Request, db: Session) -> tuple[LoginChallenge | None, str | None]:
    data = unsign("pending", request.cookies.get(PENDING_COOKIE), get_settings().code_minutes * 60)
    if not data:
        return None, None
    try:
        challenge = db.get(LoginChallenge, uuid.UUID(data["cid"]))
    except (KeyError, ValueError):
        return None, None
    if challenge is None or challenge.used_at is not None or challenge.expires_at <= utcnow():
        return None, None
    return challenge, data.get("next") or None


def _pending_challenge(request: Request, db: Session) -> LoginChallenge | None:
    return _pending(request, db)[0]


def _finish_sign_in(db: Session, request: Request, user: User, remember: bool, next_url: str | None = None):
    memberships = user.memberships
    organization_id = memberships[0].organization_id if len(memberships) == 1 else None
    target = "/choose-organization" if len(memberships) > 1 else "/home"
    if next_url:
        # Back to the product that sent the person here (a path on this site only).
        target = safe_next(next_url, target)
    response = redirect(target)
    start_session(db, response, user.id, organization_id, remember, request.headers.get("user-agent"))
    response.delete_cookie(PENDING_COOKIE, path="/")
    return response


# ---------- pages ----------

@router.get("/healthz")
def healthz(db: Session = Depends(get_db)):
    """For docker and uptime checks: the service answers and its database too."""
    from fastapi.responses import JSONResponse
    from sqlalchemy import text

    try:
        db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001  (any database failure means "not healthy")
        return JSONResponse({"status": "database_unreachable"}, status_code=503)
    return {"status": "ok"}


@router.get("/")
def root(request: Request, db: Session = Depends(get_db)):
    return redirect("/home" if current_session(request, db) else "/login")


@router.get("/lang/{code}")
def choose_language(code: str, next: str | None = None):
    response = redirect(safe_next(next))
    if code in i18n.LANGUAGES:
        set_cookie(response, i18n.COOKIE, code, max_age=365 * 24 * 3600)
    return response


@router.get("/login")
def login_page(request: Request, db: Session = Depends(get_db)):
    next_url = safe_next(request.query_params.get("next"), "")
    if current_session(request, db):
        return redirect(next_url or "/home")
    return render(request, "login.html", notice=_notice(request), next_url=next_url)


@router.post("/login")
def login(
    request: Request,
    db: Session = Depends(get_db),
    email: str = Form(""),
    password: str = Form(""),
    remember: str | None = Form(None),
    next: str = Form(""),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    next_url = safe_next(next, "")
    email = _normal_email(email)
    now = utcnow()
    user = db.scalar(select(User).where(User.email == email)) if email else None

    if user and user.locked_until and user.locked_until > now:
        return render(request, "login.html", 429, error="login.locked", email=email, next_url=next_url,
                      error_args={"minutes": settings.lock_minutes})

    ok = verify_password(user.password_hash if user else None, password)
    if not ok or not user.is_active:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= settings.login_max_failures:
                user.locked_until = now + timedelta(minutes=settings.lock_minutes)
                user.failed_logins = 0
            db.commit()
        return render(request, "login.html", 400, error="login.wrong", email=email, next_url=next_url)

    user.failed_logins = 0
    user.locked_until = None
    db.commit()

    trusted = unsign("trusted", request.cookies.get(TRUSTED_COOKIE), settings.trusted_device_days * 86400)
    if trusted and trusted.get("uid") == str(user.id) and user.email_verified_at:
        return _finish_sign_in(db, request, user, remember=bool(remember), next_url=next_url)

    return _to_verify(_second_step(db, user, remember=bool(remember)), next_url=next_url)


@router.get("/signup")
def signup_redirect():
    # Businesses are set up by Nezal; people ask for access instead.
    return redirect("/request-access")


@router.get("/verify")
def verify_page(request: Request, db: Session = Depends(get_db)):
    challenge = _pending_challenge(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)
    return _verify_page(request, user, challenge, notice=_notice(request))


@router.post("/verify")
def verify(
    request: Request,
    db: Session = Depends(get_db),
    code: str = Form(""),
    trust: str | None = Form(None),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    challenge, next_url = _pending(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)

    if challenge.attempts >= settings.code_max_attempts:
        challenge.used_at = utcnow()
        db.commit()
        return redirect("/login?notice=too_many")

    digits = "".join(ch for ch in code if ch.isdigit())
    if challenge.method == "app":
        step = None
        if user.totp_secret and user.totp_added_at:
            step = totp.verify(totp.open_sealed(user.totp_secret), digits, utcnow(), user.totp_last_step)
        # Kept only if no other sign-in used this code first: a code works once.
        used = step is not None and db.execute(
            update(User).where(User.id == user.id, User.totp_last_step < step).values(totp_last_step=step)
        ).rowcount == 1
        if not used:
            challenge.attempts += 1
            db.commit()
            return _verify_page(request, user, challenge, 400, error="verify.app_wrong")
    elif not same(hash_secret(digits), challenge.code_hash):
        challenge.attempts += 1
        db.commit()
        return _verify_page(request, user, challenge, 400, error="verify.wrong")

    now = utcnow()
    challenge.used_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now
    db.commit()
    response = _finish_sign_in(db, request, user, remember=challenge.remember, next_url=next_url)
    if trust == "on":
        set_cookie(
            response,
            TRUSTED_COOKIE,
            sign("trusted", {"uid": str(user.id)}),
            max_age=settings.trusted_device_days * 86400,
        )
    return response


@router.post("/verify/resend")
def resend_code(request: Request, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    challenge, next_url = _pending(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)
    wait = get_settings().resend_after_seconds
    if challenge.method == "email" and utcnow() - challenge.created_at < timedelta(seconds=wait):
        return _verify_page(request, user, challenge, 429, error="verify.wait", error_args={"seconds": wait})
    switching = challenge.method == "app"  # "Email me a code instead"
    challenge.used_at = utcnow()
    db.commit()
    return _to_verify(_issue_code(db, user, remember=challenge.remember), notice="sent_email" if switching else "resent",
                      next_url=next_url)


@router.get("/forgot-password")
def forgot_page(request: Request):
    return render(request, "forgot.html")


@router.post("/forgot-password")
def forgot(request: Request, db: Session = Depends(get_db), email: str = Form(""), csrf: str = Form("")):
    check_csrf(request, csrf)
    settings = get_settings()
    user = db.scalar(select(User).where(User.email == _normal_email(email)))
    if user and user.is_active:
        token = new_token()
        db.add(
            PasswordReset(
                user_id=user.id,
                token_hash=hash_secret(token),
                expires_at=utcnow() + timedelta(minutes=settings.reset_minutes),
            )
        )
        db.commit()
        t = i18n.translator(user.locale)
        link = f"{settings.public_url}/reset-password?token={token}"
        mailer.send(
            user.email,
            t("email.reset.subject"),
            t("email.reset.body", name=user.full_name, link=link, minutes=settings.reset_minutes),
        )
    # Same answer whether or not the email is registered.
    return render(request, "forgot.html", sent=True)


def _valid_reset(db: Session, token: str) -> PasswordReset | None:
    if not token:
        return None
    reset = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == hash_secret(token)))
    if reset is None or reset.used_at is not None or reset.expires_at <= utcnow():
        return None
    return reset


@router.get("/reset-password")
def reset_page(request: Request, token: str = "", db: Session = Depends(get_db)):
    if _valid_reset(db, token) is None:
        return render(request, "reset.html", 400, invalid=True)
    return render(request, "reset.html", token=token, min_length=get_settings().min_password_length)


@router.post("/reset-password")
def reset_password(
    request: Request,
    db: Session = Depends(get_db),
    token: str = Form(""),
    password: str = Form(""),
    confirm: str = Form(""),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    reset = _valid_reset(db, token)
    if reset is None:
        return render(request, "reset.html", 400, invalid=True)
    error = None
    if len(password) < settings.min_password_length:
        error = "signup.error.password"
    elif password != confirm:
        error = "reset.mismatch"
    if error:
        return render(request, "reset.html", 400, token=token, error=error, min_length=settings.min_password_length)

    now = utcnow()
    user = db.get(User, reset.user_id)
    user.password_hash = hash_password(password)
    user.failed_logins = 0
    user.locked_until = None
    db.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .values(used_at=now)
    )
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()
    return redirect("/login?notice=password_changed")


@router.get("/choose-organization")
def choose_page(request: Request, db: Session = Depends(get_db)):
    session = current_session(request, db)
    if session is None:
        return redirect("/login")
    return render(request, "choose.html", user=session.user, memberships=session.user.memberships)


@router.post("/choose-organization")
def choose(request: Request, db: Session = Depends(get_db), organization_id: str = Form(""), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = current_session(request, db)
    if session is None:
        return redirect("/login")
    try:
        chosen = uuid.UUID(organization_id)
    except ValueError:
        chosen = None
    if chosen not in {m.organization_id for m in session.user.memberships}:
        return render(
            request, "choose.html", 404, user=session.user, memberships=session.user.memberships, error="choose.unknown"
        )
    session.organization_id = chosen
    db.commit()
    return redirect("/home")


@router.get("/home")
def home(request: Request, db: Session = Depends(get_db)):
    session = current_session(request, db)
    if session is None:
        # The installed Nezal app opens the list of applications: back to it after signing in.
        return redirect("/login?next=/home%3Fstay%3D1" if request.query_params.get("stay") else "/login")
    if session.user.is_platform_admin and not session.user.memberships and not request.query_params.get("stay"):
        return redirect("/admin")  # a Nezal super admin with no business of their own: straight to the console
    if session.organization_id is None and len(session.user.memberships) > 1:
        return redirect("/choose-organization")
    membership = next(
        (m for m in session.user.memberships if m.organization_id == session.organization_id), None
    )
    tiles = []
    suspended = membership is not None and membership.organization.status != "active"
    locked = membership is not None and not suspended and membership.organization.locked_at is not None
    bill = None
    if membership is not None and not suspended and not locked:
        org = membership.organization
        for sub_ in sorted(org.subscriptions, key=lambda x: x.application_code):
            # Only the applications this person was given: the others are not shown at all.
            if sub_.is_current() and membership.allows(sub_.application_code):
                tiles.append({"code": sub_.application_code, "name": sub_.application.name,
                              "url": app_url(sub_.application_code, org.slug), "status": sub_.status,
                              "ends_on": billing.show_date(sub_.free_until or sub_.ends_at or org.billing_due_at)})
    addable = _addable(db, membership) if not suspended and not locked else []
    if membership is not None and membership.role in ("owner", "admin") and not suspended:
        # Owners and administrators see their open invoice; everyone sees a lock.
        invoice = db.scalar(
            select(Invoice).where(Invoice.organization_id == membership.organization_id, Invoice.status == "open")
            .order_by(Invoice.due_at)
        )
        if invoice is not None:
            bill = {"number": invoice.number, "total": billing.money(invoice.total, invoice.currency),
                    "due": billing.show_date(invoice.due_at),
                    "lock": billing.show_date(invoice.lock_at(get_settings().grace_days)),
                    "overdue": invoice.due_at <= utcnow(), "url": f"/invoices/{invoice.id}"}
    # Everyone goes straight into an application (the applications switch between themselves):
    # the one used last, else one they were given rather than one everyone has. ?stay=1 shows this
    # page (the "My Nezal account" button); an open invoice for owners and administrators shows it too.
    if membership is not None and tiles and bill is None and not request.query_params.get("stay") \
            and not request.query_params.get("added"):
        from .oidc import LAST_APP_COOKIE

        last = request.cookies.get(LAST_APP_COOKIE)
        given = [t for t in tiles if t["code"] in membership.application_codes and t["code"] not in catalog.SELF_SERVICE]
        others = [t for t in tiles if t["code"] not in catalog.SELF_SERVICE]
        chosen = next((t for t in tiles if t["code"] == last), None) or (given or others or tiles)[0]
        return redirect(chosen["url"])
    return render(request, "home.html", user=session.user, membership=membership,
                  many=len(session.user.memberships) > 1, tiles=tiles, suspended=suspended, locked=locked,
                  bill=bill, addable=addable, added=request.query_params.get("added"),
                  trial_days=get_settings().trial_days)


def _addable(db: Session, membership) -> list[dict]:
    """For an owner: the applications Nezal offers that the business does not use now. A first time is a free
    trial; an application used before comes back without a new trial."""
    if membership is None or membership.role != "owner":
        return []
    org = membership.organization
    had = {s.application_code: s for s in org.subscriptions}
    out = []
    for app in db.scalars(select(Application).where(Application.available.is_(True)).order_by(Application.name)):
        sub = had.get(app.code)
        if sub is not None and sub.is_current():
            continue
        out.append({"code": app.code, "name": app.name, "description": app.description, "trial": sub is None})
    return out


@router.get("/get-app/{code}")
def get_app(request: Request, code: str, db: Session = Depends(get_db)):
    """"Download" on the public page: after signing in, the person's own business's address for that application,
    with its install window open (apps are installed from their own address: hr.<business>...)."""
    if code not in {c for c, *_ in catalog.APPLICATIONS}:
        return redirect("/welcome")
    session = current_session(request, db)
    if session is None:
        return redirect(f"/login?next=/get-app/{code}")
    usable = [m for m in session.user.memberships
              if m.organization.status == "active" and m.organization.locked_at is None and m.allows(code)
              and any(s.application_code == code and s.is_current() for s in m.organization.subscriptions)]
    chosen = next((m for m in usable if m.organization_id == session.organization_id), None) or \
        (usable[0] if len(usable) == 1 else None)
    if chosen is None:
        # Not in any of the person's businesses (the account page shows how to add it), or in several: choose one.
        return redirect("/choose-organization" if len(usable) > 1 else "/home?stay=1")
    if session.organization_id != chosen.organization_id:
        session.organization_id = chosen.organization_id
        db.commit()
    return redirect(app_url(code, chosen.organization.slug).rstrip("/") + "/?install=1")


@router.post("/applications/{code}/add")
def add_application(request: Request, code: str, db: Session = Depends(get_db), csrf: str = Form("")):
    """An owner adds an application to the business: a free trial the first time, else back at once (billed from
    the next invoice)."""
    check_csrf(request, csrf)
    session = current_session(request, db)
    if session is None:
        return redirect("/login")
    membership = next((m for m in session.user.memberships if m.organization_id == session.organization_id), None)
    org = membership.organization if membership else None
    if membership is None or membership.role != "owner" or org.status != "active" or org.locked_at is not None:
        return render(request, "access.html", 403, problem="access.owner_only", org=org.name if org else "", app=code)
    app = db.get(Application, code)
    if app is None or not app.available:
        return redirect("/home?stay=1")
    sub = next((s for s in org.subscriptions if s.application_code == code), None)
    if sub is not None and sub.is_current():
        return redirect(f"/home?added={code}")
    now = utcnow()
    if sub is None:
        free_until = billing.end_of_day(billing.local_date(now) + timedelta(days=get_settings().trial_days))
        sub = Subscription(organization_id=org.id, application_code=code, status="trial", free_until=free_until)
        db.add(sub)
        kind = "trial"
    else:
        sub.status, sub.ends_at, sub.free_until, sub.started_at = "active", None, None, now
        kind = "again"
    audit(db, session.user, "subscription.self_add", org.slug, app=code, kind=kind)
    db.commit()
    return redirect(f"/home?added={code}")


@router.get("/signout")
def signout_page(request: Request, db: Session = Depends(get_db)):
    """Where an application's "sign out" lands: one click signs out of Nezal (a form, so another
    site cannot sign people out behind their back)."""
    session = current_session(request, db)
    if session is None:
        return redirect("/login?notice=signed_out")
    return render(request, "signout.html", user=session.user)


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db), csrf: str = Form("")):
    check_csrf(request, csrf)
    session = current_session(request, db)
    if session is not None:
        session.revoked_at = utcnow()
        db.commit()
    response = redirect("/login?notice=signed_out")
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


# ---------- a Nezal invoice, to view and print ----------

@router.get("/invoices/{invoice_id}")
def invoice_print(request: Request, invoice_id: uuid.UUID, db: Session = Depends(get_db)):
    """For the company's owners and administrators (from their account or the invoice email) and super admins."""
    from .. import invoice_design as design_rules

    session = current_session(request, db)
    if session is None:
        return redirect(f"/login?next=/invoices/{invoice_id}")
    invoice = db.get(Invoice, invoice_id)
    if invoice is None or not design_rules.may_see(db, session.user, invoice):
        return Response(status_code=404)
    back = f"/admin/invoices/{invoice.id}" if session.user.is_platform_admin else "/home?stay=1"
    return render(request, "invoice_print.html", design=design_rules.current(db), inv=design_rules.view(db, invoice),
                  logo=design_rules.logo_url(db), preview=False, back=back)


@router.get("/invoice-logo")
def invoice_logo(db: Session = Depends(get_db)):
    """Nezal's logo on its invoices (not secret: it is printed on every invoice)."""
    from .. import invoice_design as design_rules

    saved = design_rules.row(db)
    if saved is None or not saved.logo_type or saved.logo is None:
        return Response(status_code=404)
    return Response(saved.logo, media_type=saved.logo_type, headers={
        "X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=86400",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


@router.post("/verify/app")
def use_app_instead(request: Request, db: Session = Depends(get_db), csrf: str = Form("")):
    """From an emailed code back to the authenticator app (for someone who has one)."""
    check_csrf(request, csrf)
    challenge, next_url = _pending(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)
    if not user.totp_added_at:
        return redirect("/verify")
    challenge.used_at = utcnow()
    db.commit()
    return _to_verify(_issue_app_challenge(db, user, remember=challenge.remember), next_url=next_url)
