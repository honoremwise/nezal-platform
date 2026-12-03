"""Shared pieces for the pages: templates, CSRF protection, cookies and the signed-in session."""

import secrets
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n
from .config import get_settings
from .models import UserSession, utcnow
from .security import hash_secret, new_token, same

templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _asset_version() -> str:
    """Changes whenever a style or script file changes, so browsers never keep an old copy."""
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(p for p in (Path(__file__).parent / "static").rglob("*") if p.is_file()):
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


ASSET_VERSION = _asset_version()

CSRF_COOKIE = "nezal_csrf"
SESSION_COOKIE = "nezal_session"
PENDING_COOKIE = "nezal_pending"
TRUSTED_COOKIE = "nezal_trusted"


def render(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    lang = i18n.pick_language(request)
    context.update(
        t=i18n.translator(lang),
        lang=lang,
        languages=i18n.LANGUAGES,
        csrf=request.state.csrf,
        path=request.url.path,
        v=ASSET_VERSION,
        theme=request.cookies.get("nezal_theme") if request.cookies.get("nezal_theme") in ("light", "dark") else "light",
    )
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def set_cookie(response: Response, name: str, value: str, max_age: int | None = None) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
        path="/",
    )


async def csrf_middleware(request: Request, call_next):
    """Double-submit cookie: every form carries the same random value as the cookie."""
    token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(24)
    request.state.csrf = token
    response = await call_next(request)
    if request.cookies.get(CSRF_COOKIE) != token:
        set_cookie(response, CSRF_COOKIE, token)
    return response


def check_csrf(request: Request, submitted: str) -> None:
    cookie = request.cookies.get(CSRF_COOKIE)
    if not cookie or not submitted or not same(cookie, submitted):
        raise HTTPException(status_code=403, detail="The form expired. Reload the page and try again.")


def safe_next(target: str | None, default: str = "/login") -> str:
    """Only paths on this site: never redirect to another domain."""
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return default


def start_session(
    db: Session, response: Response, user_id, organization_id=None, remember: bool = False, user_agent: str | None = None
) -> UserSession:
    settings = get_settings()
    token = new_token()
    lifetime = timedelta(days=settings.remember_days) if remember else timedelta(hours=settings.session_hours)
    session = UserSession(
        user_id=user_id,
        organization_id=organization_id,
        token_hash=hash_secret(token),
        user_agent=(user_agent or "")[:255] or None,
        expires_at=utcnow() + lifetime,
    )
    db.add(session)
    db.commit()
    set_cookie(response, SESSION_COOKIE, token, max_age=int(lifetime.total_seconds()) if remember else None)
    return session


def current_session(request: Request, db: Session) -> UserSession | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    now: datetime = utcnow()
    session = db.scalar(select(UserSession).where(UserSession.token_hash == hash_secret(token)))
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        return None
    if not session.user.is_active:
        return None
    return session


def mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}•••@{domain}"
