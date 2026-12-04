"""/auth/login, /auth/callback and /auth/logout: signing in through Nezal."""

import secrets
import time
from html import escape
from urllib.parse import urlencode

import jwt
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import auth
from ..config import get_settings
from ..db import tenant_session
from ..models import Business

router = APIRouter(prefix="/auth")


def _safe_next(value: str | None) -> str:
    return value if value and value.startswith("/") and not value.startswith("//") else "/"


def _problem(message: str, status: int = 400) -> HTMLResponse:
    body = (
        "<!doctype html><meta charset=utf-8><title>Nezal Finance</title>"
        "<body style='font-family:system-ui;max-width:520px;margin:15vh auto;padding:0 16px;color:#13203B'>"
        f"<h1>Sign-in did not work</h1><p>{escape(message)}</p><p><a href='/auth/login'>Try again</a></p>"
    )
    return HTMLResponse(body, status_code=status)


@router.get("/login")
def login(request: Request, next: str = "/"):
    settings = get_settings()
    slug = auth.business_slug(request)
    if slug is None:
        return _problem("This address does not belong to a Nezal business.", 404)
    verifier, state = auth.new_verifier(), secrets.token_urlsafe(24)
    query = urlencode({
        "client_id": settings.client_id, "redirect_uri": auth.callback_url(slug), "response_type": "code",
        "scope": "openid profile email", "state": state, "code_challenge": auth.challenge_for(verifier),
        "code_challenge_method": "S256",
    })
    response = RedirectResponse(f"{settings.identity_public_url}/authorize?{query}", 302)
    pending = auth.pack_pending({"state": state, "verifier": verifier, "next": _safe_next(next), "slug": slug})
    auth.set_cookie(response, auth.PENDING_COOKIE, pending, auth.PENDING_SECONDS)
    return response


def remember_business(person: auth.Person) -> None:
    """Keep this product's copy of the business up to date; give a new business its chart of accounts and VAT rates."""
    from ..service import starter

    with tenant_session(person.org_id) as db:
        business = db.get(Business, person.org_id)
        if business is None:
            db.add(Business(id=person.org_id, slug=person.org_slug, name=person.org_name))
            db.flush()
        else:
            business.slug, business.name = person.org_slug, person.org_name
        starter(db, person.org_id)
        remember_member(db, person.org_id, person.email, person.name, person.role, person.app_role, True)
        db.commit()


def remember_member(db, org_id, email: str | None, name: str | None, role: str | None, app_role: str | None, active: bool) -> None:
    """Who uses Nezal Finance in this business (approvals named by role are emailed to them)."""
    from sqlalchemy import select

    from ..models import Member, utcnow

    email = (email or "").strip().lower()
    if not email or email.endswith(".api"):
        return
    m = db.scalar(select(Member).where(Member.org_id == org_id, Member.email == email))
    if m is None:
        if not active:
            return
        m = Member(org_id=org_id, email=email[:254])
        db.add(m)
    m.name = (name or m.name or email)[:120]
    m.role = (role or m.role or "member")[:20]
    m.app_role = (app_role or m.app_role or "staff")[:10]
    m.is_active, m.seen_at = active, utcnow()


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
        return _problem("This business does not use Nezal Finance.", 403)

    person = auth.person_from_claims(claims)
    remember_business(person)
    response = RedirectResponse(pending["next"], 302)
    auth.set_cookie(response, auth.SESSION_COOKIE, auth.pack_session(person), max(person.expires - int(time.time()), 60))
    auth.set_cookie(response, auth.CSRF_COOKIE, secrets.token_urlsafe(24), 12 * 3600, http_only=False)
    response.delete_cookie(auth.PENDING_COOKIE, path="/")
    return response


@router.get("/logout")
def logout():
    # Signing out of the POS also signs out of Nezal (one click there), or the account page
    # would sign the person straight back in.
    response = RedirectResponse(f"{get_settings().identity_public_url}/signout", 302)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return response
