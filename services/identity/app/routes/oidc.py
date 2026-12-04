"""OpenID Connect for Nezal products: authorization code flow with PKCE.

A product such as pos.kasha.nezal.com sends the person to /authorize. We check they are signed
in, belong to Kasha, and that Kasha subscribes to that product, then hand back a one-time code
that the product exchanges at /token for signed tokens.
"""

import re
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

import jwt
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import tokens
from ..config import get_settings
from ..db import get_db
from ..models import AuthorizationCode, Membership, OAuthClient, Organization, User, utcnow
from ..security import hash_secret, new_token
from ..web import current_session, redirect, render

router = APIRouter()


def _redirect_pattern(template: str) -> re.Pattern:
    settings = get_settings()
    pattern = re.escape(template)
    pattern = pattern.replace(re.escape("{scheme}"), re.escape(settings.public_scheme))
    pattern = pattern.replace(re.escape("{domain}"), re.escape(settings.base_domain))
    pattern = pattern.replace(re.escape("{org}"), r"(?P<org>[a-z0-9-]{3,32})")
    return re.compile(f"^{pattern}$")


LAST_APP_COOKIE = "nezal_last_app"


def match_redirect(client: OAuthClient, redirect_uri: str) -> str | None:
    """The business short name inside an allowed redirect address, or None."""
    found = _redirect_pattern(client.redirect_uri_template).match(redirect_uri or "")
    return found.group("org") if found else None


def _back_to_client(redirect_uri: str, **params) -> RedirectResponse:
    separator = "&" if urlsplit(redirect_uri).query else "?"
    return RedirectResponse(redirect_uri + separator + urlencode({k: v for k, v in params.items() if v}), 302)


def _app_url(application_code: str, slug: str) -> str:
    settings = get_settings()
    return f"{settings.public_scheme}://{application_code}.{slug}.{settings.base_domain}"


@router.get("/.well-known/openid-configuration")
def discovery():
    base = tokens.issuer()
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/authorize",
        "token_endpoint": f"{base}/token",
        "userinfo_endpoint": f"{base}/userinfo",
        "jwks_uri": f"{base}/jwks.json",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["RS256"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": ["openid", "profile", "email"],
    }


@router.get("/jwks.json")
def jwks():
    return tokens.jwks()


@router.get("/authorize")
def authorize(
    request: Request,
    db: Session = Depends(get_db),
    client_id: str = "",
    redirect_uri: str = "",
    response_type: str = "",
    scope: str = "",
    state: str = "",
    nonce: str = "",
    code_challenge: str = "",
    code_challenge_method: str = "",
    prompt: str = "",
):
    client = db.get(OAuthClient, client_id) if client_id else None
    slug = match_redirect(client, redirect_uri) if client else None
    if client is None or slug is None:
        # Never send anyone to an address we do not know.
        return render(request, "access.html", 400, problem="access.bad_request")

    if response_type != "code" or "openid" not in scope.split() or code_challenge_method != "S256" or not (
        43 <= len(code_challenge) <= 128
    ):
        return _back_to_client(redirect_uri, error="invalid_request", state=state)

    session = current_session(request, db)
    if session is not None and "login" in prompt.split():
        # The application asks for the password again (e.g. its administrator signed this person out):
        # end the sign-in here too, then come back without the prompt.
        session.revoked_at = utcnow()
        db.commit()
        session = None
    if session is None:
        query = urlencode([(k, v) for k, v in request.query_params.multi_items() if k != "prompt"])
        return redirect("/login?" + urlencode({"next": str(request.url.path) + "?" + query}))

    organization = db.scalar(select(Organization).where(Organization.slug == slug))
    if organization is None:
        return render(request, "access.html", 404, problem="access.unknown_business")
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == session.user_id, Membership.organization_id == organization.id
        )
    )
    if membership is None:
        return render(request, "access.html", 403, problem="access.not_member", org=organization.name)
    if organization.status != "active":
        return render(request, "access.html", 403, problem="access.suspended", org=organization.name)
    if organization.locked_at is not None:
        return render(request, "access.html", 403, problem="access.locked", org=organization.name)
    if not organization.can_use(client.application_code):
        return render(
            request,
            "access.html",
            403,
            problem="access.not_subscribed",
            org=organization.name,
            app=client.application_code,
        )
    if not membership.allows(client.application_code):
        # Said the same way as an application the business does not have: people without
        # access are not told which applications their business uses.
        return render(
            request,
            "access.html",
            403,
            problem="access.not_subscribed",
            org=organization.name,
            app=client.application_code,
        )

    code = new_token()
    db.add(
        AuthorizationCode(
            code_hash=hash_secret(code),
            client_id=client.client_id,
            user_id=session.user_id,
            organization_id=organization.id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            nonce=nonce or None,
            auth_time=session.created_at,
            expires_at=utcnow() + timedelta(seconds=get_settings().authorization_code_seconds),
        )
    )
    db.commit()
    response = _back_to_client(redirect_uri, code=code, state=state)
    # Remembered so the next sign-in goes straight back into this application.
    response.set_cookie(LAST_APP_COOKIE, client.application_code, max_age=365 * 24 * 3600, httponly=True,
                        samesite="lax", secure=get_settings().cookie_secure, path="/")
    return response


def _token_error(error: str, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": error}, status_code=status, headers={"Cache-Control": "no-store"})


@router.post("/token")
def token(
    db: Session = Depends(get_db),
    grant_type: str = Form(""),
    code: str = Form(""),
    redirect_uri: str = Form(""),
    client_id: str = Form(""),
    code_verifier: str = Form(""),
):
    if grant_type != "authorization_code":
        return _token_error("unsupported_grant_type")
    grant = db.scalar(select(AuthorizationCode).where(AuthorizationCode.code_hash == hash_secret(code))) if code else None
    now = utcnow()
    if grant is None or grant.used_at is not None or grant.expires_at <= now:
        return _token_error("invalid_grant")
    # A code is spent on the first attempt, right or wrong.
    grant.used_at = now
    db.commit()
    if grant.client_id != client_id or grant.redirect_uri != redirect_uri:
        return _token_error("invalid_grant")
    if not tokens.pkce_matches(code_verifier, grant.code_challenge):
        return _token_error("invalid_grant")

    client = db.get(OAuthClient, client_id)
    user = db.get(User, grant.user_id)
    organization = db.get(Organization, grant.organization_id)
    membership = db.scalar(
        select(Membership).where(Membership.user_id == user.id, Membership.organization_id == organization.id)
    )
    if (not user.is_active or membership is None or not organization.can_use(client.application_code)
            or not membership.allows(client.application_code)):
        return _token_error("invalid_grant")

    access, lifetime = tokens.access_token(
        user=user,
        organization=organization,
        role=membership.role,
        application_code=client.application_code,
        client_id=client.client_id,
        app_role=membership.app_role(client.application_code),
        my_apps=[code for code in organization.current_applications() if membership.allows(code)],
        auth_time=grant.auth_time,
    )
    return JSONResponse(
        {
            "access_token": access,
            "token_type": "Bearer",
            "expires_in": lifetime,
            "id_token": tokens.id_token(user=user, organization=organization, client_id=client.client_id, nonce=grant.nonce),
            "scope": "openid profile email",
        },
        headers={"Cache-Control": "no-store", "Pragma": "no-cache"},
    )


@router.get("/userinfo")
def userinfo(request: Request):
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return JSONResponse({"error": "invalid_token"}, 401, headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = tokens.read_access_token(header[7:])
    except jwt.InvalidTokenError:
        return JSONResponse({"error": "invalid_token"}, 401, headers={"WWW-Authenticate": "Bearer"})
    keep = ("sub", "name", "email", "locale", "org", "org_slug", "org_name", "role", "app_role", "apps", "my_apps", "paid")
    return {k: claims[k] for k in keep if k in claims}


app_url = _app_url
