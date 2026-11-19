"""/auth/login, /auth/callback and /auth/logout: signing in through Nezal."""

import secrets
import uuid
import time
from html import escape
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select

from .. import auth
from ..config import get_settings
from ..db import tenant_session
from ..models import Business, Checklist, ChecklistItem, HrSession, LeaveType, PayGroup, utcnow

router = APIRouter(prefix="/auth")
DEVICE_COOKIE = "hr_device"


def _safe_next(value: str | None) -> str:
    return value if value and value.startswith("/") and not value.startswith("//") else "/"


def _problem(message: str, status: int = 400) -> HTMLResponse:
    body = (
        "<!doctype html><meta charset=utf-8><title>Nezal HR</title>"
        "<body style='font-family:system-ui;max-width:520px;margin:15vh auto;padding:0 16px;color:#13203B'>"
        f"<h1>Sign-in did not work</h1><p>{escape(message)}</p><p><a href='/auth/login'>Try again</a></p>"
    )
    return HTMLResponse(body, status_code=status)


@router.get("/login")
def login(request: Request, next: str = "/", again: bool = False):
    settings = get_settings()
    slug = auth.business_slug(request)
    if slug is None:
        return _problem("This address does not belong to a Nezal business.", 404)
    verifier, state = auth.new_verifier(), secrets.token_urlsafe(24)
    query = urlencode({
        "client_id": settings.client_id, "redirect_uri": auth.callback_url(slug), "response_type": "code",
        "scope": "openid profile email", "state": state, "code_challenge": auth.challenge_for(verifier),
        "code_challenge_method": "S256", **({"prompt": "login"} if again else {}),
    })
    response = RedirectResponse(f"{settings.identity_public_url}/authorize?{query}", 302)
    pending = auth.pack_pending({"state": state, "verifier": verifier, "next": _safe_next(next), "slug": slug})
    auth.set_cookie(response, auth.PENDING_COOKIE, pending, auth.PENDING_SECONDS)
    return response


# A new business starts with these; owners rename, change or add to them.
DEFAULT_LEAVE = (("Annual leave", True, True), ("Sick leave", False, True), ("Maternity leave", False, True),
                 ("Paternity leave", False, True), ("Circumstantial leave", False, True), ("Unpaid leave", False, False))


STARTER_CHECKLISTS = {
    ("Joining", "onboarding"): [
        ("Prepare the contract and have it signed", "hr", -3), ("Copy of national ID and RSSB number", "hr", 0),
        ("Give access to Nezal (Team page)", "hr", 0), ("Give work tools, keys and uniform", "manager", 0),
        ("Introduce to the team", "manager", 0), ("Read the staff rules and job description", "employee", 3),
        ("Check-in after the first month", "manager", 30),
    ],
    ("Leaving", "offboarding"): [
        ("Talk about why they are leaving", "manager", -3), ("Hand over work in progress", "employee", -1),
        ("Return work tools, keys and uniform", "employee", 0), ("Remove access to Nezal (Team page)", "hr", 0),
        ("Settle final pay and leave not taken", "hr", 0), ("Certificate of employment", "hr", 7),
    ],
}


def add_starter_checklists(db, org_id) -> None:
    """Starting checklists for a business; owners and HR managers change them."""
    for (name, kind), items in STARTER_CHECKLISTS.items():
        checklist = Checklist(org_id=org_id, name=name, kind=kind)
        for i, (title, assignee, days) in enumerate(items):
            checklist.items.append(ChecklistItem(org_id=org_id, position=i, title=title, assignee=assignee, days=days))
        db.add(checklist)


def ensure_business(org_id, slug: str, name: str) -> None:
    """Keep this product's copy of the business up to date; give a new business its leave types."""
    with tenant_session(org_id) as db:
        business = db.get(Business, org_id)
        if business is None:
            db.add(Business(id=org_id, slug=slug, name=name))
            db.flush()
        else:
            business.slug, business.name = slug, name
        if db.scalar(select(LeaveType.id).where(LeaveType.org_id == org_id).limit(1)) is None:
            for leave_name, annual, paid in DEFAULT_LEAVE:
                db.add(LeaveType(org_id=org_id, name=leave_name, is_annual=annual, paid=paid, is_active=True))
        if db.scalar(select(PayGroup.id).where(PayGroup.org_id == org_id).limit(1)) is None:
            db.add(PayGroup(org_id=org_id, name="Rwanda payroll", country="RW", currency="RWF", frequency="monthly",
                            weekly_hours=40, overtime_multiplier="1", is_active=True))
        business = db.get(Business, org_id)
        if not business.checklists_added:
            add_starter_checklists(db, org_id)
            business.checklists_added = True
        db.commit()


def remember_business(person: auth.Person) -> None:
    ensure_business(person.org_id, person.org_slug, person.org_name)


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    settings = get_settings()
    pending = auth.unpack_pending(request.cookies.get(auth.PENDING_COOKIE))
    slug = auth.business_slug(request)
    if error:
        return _problem("Nezal did not accept this sign-in request.")
    if pending is None or not code or not secrets.compare_digest(state, pending.get("state", "")) or pending.get("slug") != slug:
        return _problem("The sign-in took too long or was started elsewhere.")
    try:
        tokens = auth.fetch_tokens(code, auth.callback_url(slug), pending["verifier"])
        claims = auth.read_access_token(tokens["access_token"])
    except (ValueError, KeyError, jwt.InvalidTokenError, OSError):
        return _problem("Nezal's answer could not be checked.", 502)
    if claims.get("org_slug") != slug or settings.application_code not in claims.get("apps", []):
        return _problem("This business does not use Nezal HR.", 403)

    person = auth.person_from_claims(claims)
    remember_business(person)
    device = request.cookies.get(DEVICE_COOKIE) or secrets.token_urlsafe(24)
    with tenant_session(person.org_id) as db:
        # Signed out by an owner since the password was last typed: type it again.
        forced = db.scalar(select(func.max(HrSession.ended_at)).where(
            HrSession.org_id == person.org_id, HrSession.user_id == person.user_id, HrSession.ended_by.is_not(None)))
        auth_time = claims.get("auth_time")
        if forced is not None and auth_time is not None and int(auth_time) < forced.timestamp():
            return RedirectResponse("/auth/login?" + urlencode({"again": "1", "next": pending["next"]}), 302)
        s = db.scalar(select(HrSession).where(HrSession.org_id == person.org_id, HrSession.user_id == person.user_id,
                                              HrSession.device == device[:64], HrSession.ended_at.is_(None)))
        if s is None:
            s = HrSession(org_id=person.org_id, user_id=person.user_id, device=device[:64], name=(person.name or person.email)[:120],
                          email=person.email[:254])
            db.add(s)
        s.role = person.role[:10]
        s.ip = (request.client.host if request.client else None)
        s.user_agent = (request.headers.get("user-agent") or "")[:300] or None
        s.last_seen = utcnow()
        db.commit()
        person.sid = str(s.id)
    response = RedirectResponse(pending["next"], 302)
    auth.set_cookie(response, DEVICE_COOKIE, device, 400 * 24 * 3600)
    auth.set_cookie(response, auth.SESSION_COOKIE, auth.pack_session(person), max(person.expires - int(time.time()), 60))
    auth.set_cookie(response, auth.CSRF_COOKIE, secrets.token_urlsafe(24), 12 * 3600, http_only=False)
    response.delete_cookie(auth.PENDING_COOKIE, path="/")
    return response


@router.get("/logout")
def logout(request: Request):
    # Signing out of HR also signs out of Nezal (one click there), or the account page
    # would sign the person straight back in.
    person = auth.unpack_session(request.cookies.get(auth.SESSION_COOKIE))
    if person is not None and person.sid:
        with tenant_session(person.org_id) as db:
            s = db.get(HrSession, uuid.UUID(person.sid))
            if s is not None and s.ended_at is None:
                s.ended_at = utcnow()
                db.commit()
    response = RedirectResponse(f"{get_settings().identity_public_url}/signout", 302)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return response
