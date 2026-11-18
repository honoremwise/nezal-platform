"""Sign-in, sign-up, emailed codes, password reset and choosing a business."""

import uuid
from datetime import timedelta

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import i18n, mailer
from ..config import get_settings
from ..db import get_db
from ..models import (
    BUSINESS_TYPES,
    LoginChallenge,
    Membership,
    Organization,
    PasswordReset,
    User,
    UserSession,
    utcnow,
)
from ..security import hash_password, hash_secret, new_code, new_token, same, sign, unsign, verify_password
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


def _to_verify(challenge: LoginChallenge, notice: str | None = None):
    response = redirect("/verify" + (f"?notice={notice}" if notice else ""))
    set_cookie(
        response,
        PENDING_COOKIE,
        sign("pending", {"cid": str(challenge.id)}),
        max_age=get_settings().code_minutes * 60,
    )
    return response


def _pending_challenge(request: Request, db: Session) -> LoginChallenge | None:
    data = unsign("pending", request.cookies.get(PENDING_COOKIE), get_settings().code_minutes * 60)
    if not data:
        return None
    try:
        challenge = db.get(LoginChallenge, uuid.UUID(data["cid"]))
    except (KeyError, ValueError):
        return None
    if challenge is None or challenge.used_at is not None or challenge.expires_at <= utcnow():
        return None
    return challenge


def _finish_sign_in(db: Session, request: Request, user: User, remember: bool):
    memberships = user.memberships
    organization_id = memberships[0].organization_id if len(memberships) == 1 else None
    target = "/choose-organization" if len(memberships) > 1 else "/home"
    response = redirect(target)
    start_session(db, response, user.id, organization_id, remember, request.headers.get("user-agent"))
    response.delete_cookie(PENDING_COOKIE, path="/")
    return response


# ---------- pages ----------

@router.get("/healthz")
def healthz():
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
    if current_session(request, db):
        return redirect("/home")
    return render(request, "login.html", notice=_notice(request))


@router.post("/login")
def login(
    request: Request,
    db: Session = Depends(get_db),
    email: str = Form(""),
    password: str = Form(""),
    remember: str | None = Form(None),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    email = _normal_email(email)
    now = utcnow()
    user = db.scalar(select(User).where(User.email == email)) if email else None

    if user and user.locked_until and user.locked_until > now:
        return render(request, "login.html", 429, error="login.locked", email=email,
                      error_args={"minutes": settings.lock_minutes})

    ok = verify_password(user.password_hash if user else None, password)
    if not ok or not user.is_active:
        if user:
            user.failed_logins += 1
            if user.failed_logins >= settings.login_max_failures:
                user.locked_until = now + timedelta(minutes=settings.lock_minutes)
                user.failed_logins = 0
            db.commit()
        return render(request, "login.html", 400, error="login.wrong", email=email)

    user.failed_logins = 0
    user.locked_until = None
    db.commit()

    trusted = unsign("trusted", request.cookies.get(TRUSTED_COOKIE), settings.trusted_device_days * 86400)
    if trusted and trusted.get("uid") == str(user.id) and user.email_verified_at:
        return _finish_sign_in(db, request, user, remember=bool(remember))

    return _to_verify(_issue_code(db, user, remember=bool(remember)))


@router.get("/signup")
def signup_page(request: Request):
    settings = get_settings()
    return render(request, "signup.html", form={}, countries=settings.countries, business_types=BUSINESS_TYPES,
                  min_length=settings.min_password_length)


@router.post("/signup")
def signup(
    request: Request,
    db: Session = Depends(get_db),
    full_name: str = Form(""),
    phone: str = Form(""),
    business_name: str = Form(""),
    business_type: str = Form(""),
    country: str = Form(""),
    email: str = Form(""),
    password: str = Form(""),
    terms: str | None = Form(None),
    csrf: str = Form(""),
):
    check_csrf(request, csrf)
    settings = get_settings()
    form = {
        "full_name": full_name.strip(),
        "phone": phone.strip(),
        "business_name": business_name.strip(),
        "business_type": business_type,
        "country": country,
        "email": _normal_email(email),
    }
    errors: dict[str, str] = {}
    if not form["full_name"]:
        errors["full_name"] = "signup.error.required"
    if not form["business_name"]:
        errors["business_name"] = "signup.error.required"
    if business_type not in BUSINESS_TYPES:
        errors["business_type"] = "signup.error.required"
    if country not in settings.countries:
        errors["country"] = "signup.error.required"
    try:
        form["email"] = validate_email(form["email"], check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        errors["email"] = "signup.error.email"
    if len(password) < settings.min_password_length:
        errors["password"] = "signup.error.password"
    if terms != "on":
        errors["terms"] = "signup.error.terms"
    if "email" not in errors and db.scalar(select(User.id).where(User.email == form["email"])):
        errors["email"] = "signup.error.exists"

    if errors:
        return render(
            request,
            "signup.html",
            400,
            form=form,
            errors=errors,
            countries=settings.countries,
            business_types=BUSINESS_TYPES,
            min_length=settings.min_password_length,
        )

    user = User(
        email=form["email"],
        full_name=form["full_name"],
        phone=form["phone"] or None,
        password_hash=hash_password(password),
        locale=i18n.pick_language(request),
    )
    organization = Organization(name=form["business_name"], business_type=business_type, country=country)
    db.add_all([user, organization])
    db.flush()
    db.add(Membership(user_id=user.id, organization_id=organization.id, role="owner"))
    db.commit()
    db.refresh(user)
    return _to_verify(_issue_code(db, user, remember=False))


@router.get("/verify")
def verify_page(request: Request, db: Session = Depends(get_db)):
    challenge = _pending_challenge(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)
    return render(request, "verify.html", masked=mask_email(user.email), notice=_notice(request))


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
    challenge = _pending_challenge(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)

    if challenge.attempts >= settings.code_max_attempts:
        challenge.used_at = utcnow()
        db.commit()
        return redirect("/login?notice=too_many")

    digits = "".join(ch for ch in code if ch.isdigit())
    if not same(hash_secret(digits), challenge.code_hash):
        challenge.attempts += 1
        db.commit()
        return render(request, "verify.html", 400, masked=mask_email(user.email), error="verify.wrong")

    now = utcnow()
    challenge.used_at = now
    if user.email_verified_at is None:
        user.email_verified_at = now
    db.commit()
    response = _finish_sign_in(db, request, user, remember=challenge.remember)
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
    challenge = _pending_challenge(request, db)
    if challenge is None:
        return redirect("/login?notice=expired")
    user = db.get(User, challenge.user_id)
    wait = get_settings().resend_after_seconds
    if utcnow() - challenge.created_at < timedelta(seconds=wait):
        return render(request, "verify.html", 429, masked=mask_email(user.email), error="verify.wait",
                      error_args={"seconds": wait})
    challenge.used_at = utcnow()
    db.commit()
    return _to_verify(_issue_code(db, user, remember=challenge.remember), notice="resent")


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
        return redirect("/login")
    if session.organization_id is None and len(session.user.memberships) > 1:
        return redirect("/choose-organization")
    membership = next(
        (m for m in session.user.memberships if m.organization_id == session.organization_id), None
    )
    return render(request, "home.html", user=session.user, membership=membership,
                  many=len(session.user.memberships) > 1)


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
