"""Sign-in through Nezal (OpenID Connect, authorization code + PKCE), done by this server.

The browser never holds a token: after Nezal sends the person back with a code, this service
exchanges it, checks the signed access token, and keeps what it needs in a signed, HttpOnly
cookie for this business's address only. The cookie lasts as long as the token (15 minutes);
after that the screens send the person through Nezal again, which is instant while they are
signed in there, and refused if their business was suspended, locked or stopped paying for the Campus.
"""

import base64
import hashlib
import re
import secrets
import time
from dataclasses import dataclass, field
from uuid import UUID

import httpx
import jwt
from fastapi import HTTPException, Request
from itsdangerous import BadSignature, URLSafeSerializer

from .config import get_settings

SESSION_COOKIE = "campus_session"
PENDING_COOKIE = "campus_signin"
CSRF_COOKIE = "campus_csrf"
CSRF_HEADER = "x-csrf-token"
PENDING_SECONDS = 600
MANAGERS = ("owner", "admin")


@dataclass
class Person:
    user_id: UUID
    org_id: UUID
    org_slug: str
    org_name: str
    role: str
    name: str
    email: str
    locale: str
    expires: int
    app_role: str = "staff"  # "manager": staff made manager of this application only
    # The Nezal applications this person may open in this business (for the application switcher).
    my_apps: list[str] = field(default_factory=list)

    @property
    def can_manage(self) -> bool:
        """Campus administrators (the registrar's office): the university's owners and administrators, and people made
        manager of Campus. They set up the structure and keep the student records."""
        return self.role in MANAGERS or self.app_role == "manager"


def _serializer(purpose: str) -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().secret_key, salt=f"campus-{purpose}")


# ---------- which business this address is for ----------

def business_slug(request: Request) -> str | None:
    """campus.kasha.localhost -> kasha"""
    settings = get_settings()
    host = (request.headers.get("host") or "").split(":")[0].lower()
    pattern = rf"^{re.escape(settings.application_code)}\.([a-z0-9-]{{3,32}})\.{re.escape(settings.base_domain)}$"
    found = re.match(pattern, host)
    return found.group(1) if found else None


def callback_url(slug: str) -> str:
    settings = get_settings()
    return f"{settings.public_scheme}://{settings.application_code}.{slug}.{settings.base_domain}/auth/callback"


# ---------- PKCE ----------

def new_verifier() -> str:
    return secrets.token_urlsafe(48)


def challenge_for(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def pack_pending(data: dict) -> str:
    return _serializer("signin").dumps({**data, "at": int(time.time())})


def unpack_pending(value: str | None) -> dict | None:
    if not value:
        return None
    try:
        data = _serializer("signin").loads(value)
    except BadSignature:
        return None
    return data if time.time() - data.get("at", 0) <= PENDING_SECONDS else None


# ---------- talking to Nezal (replaced in tests) ----------

def fetch_tokens(code: str, redirect_uri: str, verifier: str) -> dict:
    settings = get_settings()
    response = httpx.post(
        f"{settings.identity_internal_url}/token",
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
              "client_id": settings.client_id, "code_verifier": verifier},
        timeout=10,
    )
    if response.status_code != 200:
        raise ValueError(f"token endpoint said {response.status_code}")
    return response.json()


_jwks_client: jwt.PyJWKClient | None = None


def signing_key(token: str):
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(f"{get_settings().identity_internal_url}/jwks.json", cache_keys=True)
    return _jwks_client.get_signing_key_from_jwt(token).key


def read_access_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(
        token, signing_key(token), algorithms=["RS256"], audience=settings.application_code,
        issuer=settings.identity_public_url, options={"require": ["exp", "sub", "org", "org_slug", "role"]},
    )


# ---------- the session cookie ----------

def person_from_claims(claims: dict) -> Person:
    return Person(
        user_id=UUID(claims["sub"]), org_id=UUID(claims["org"]), org_slug=claims["org_slug"],
        org_name=claims.get("org_name") or claims["org_slug"], role=claims["role"],
        name=claims.get("name") or "", email=claims.get("email") or "", locale=claims.get("locale") or "en",
        expires=int(claims["exp"]), app_role=claims.get("app_role") or "staff",
        my_apps=[str(code) for code in claims.get("my_apps") or [get_settings().application_code]][:20],
    )


def pack_session(person: Person) -> str:
    data = {**person.__dict__, "user_id": str(person.user_id), "org_id": str(person.org_id)}
    return _serializer("session").dumps(data)


def unpack_session(value: str | None) -> Person | None:
    if not value:
        return None
    try:
        data = _serializer("session").loads(value)
        person = Person(**{**data, "user_id": UUID(data["user_id"]), "org_id": UUID(data["org_id"])})
    except (BadSignature, KeyError, TypeError, ValueError):
        return None
    return person if person.expires > time.time() else None


def current_person(request: Request) -> Person:
    """The signed-in person, for this business's address. 401 sends the screens to sign in again."""
    person = unpack_session(request.cookies.get(SESSION_COOKIE))
    if person is None or person.org_slug != business_slug(request):
        raise HTTPException(status_code=401, detail={"code": "signed_out"})
    if person.app_role == "student" and not request.url.path.startswith(STUDENT_PATHS):
        raise HTTPException(status_code=403, detail={"code": "students_portal_only"})
    return person


# What a student's own Nezal account opens: their portal, who they are, their calendar and reminders.
STUDENT_PATHS = ("/api/student/", "/api/me", "/api/calendar")


def manager(request: Request) -> Person:
    person = current_person(request)
    if not person.can_manage:
        raise HTTPException(status_code=403, detail={"code": "admins_only"})
    return person


def set_cookie(response, name: str, value: str, max_age: int, http_only: bool = True) -> None:
    response.set_cookie(name, value, max_age=max_age, httponly=http_only, samesite="lax",
                        secure=get_settings().cookie_secure, path="/")
