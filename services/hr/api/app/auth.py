"""Sign-in through Nezal (OpenID Connect, authorization code + PKCE), done by this server.

The browser never holds a token: after Nezal sends the person back with a code, this service
exchanges it, checks the signed access token, and keeps what it needs in a signed, HttpOnly
cookie for this business's address only. The cookie lasts as long as the token (15 minutes);
after that the screens send the person through Nezal again, which is instant while they are
signed in there, and refused if their business was suspended, locked or stopped paying for HR.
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

SESSION_COOKIE = "hr_session"
PENDING_COOKIE = "hr_signin"
CSRF_COOKIE = "hr_csrf"
CSRF_HEADER = "x-csrf-token"
PENDING_SECONDS = 600
MANAGERS = ("owner", "admin")
STAFF_ROLES = ("admin", "payroll", "hr", "auditor")
PERMISSIONS = {
    "admin": ("people", "pay", "settings", "write", "read_pay"),
    "payroll": ("pay", "write", "read_pay"),
    "hr": ("people", "write"),
    "auditor": ("read_pay",),
}
# Paths about pay: only roles with "pay" change them, only roles with "read_pay" see them.
PAY_PATHS = ("/api/payroll", "/api/positions", "/api/charges", "/api/salary-scales", "/api/pay-changes", "/api/benefits",
             "/api/overtime", "/api/payslips", "/api/settings/pay-change-steps", "/api/company-scales", "/api/reports")
SETTINGS_PATHS = ("/api/settings", "/api/custom-fields", "/api/hr-roles", "/api/leave/types", "/api/holidays")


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
    # Their role in Nezal HR (see models.HrRole); worked out for each request by current_person.
    hr_role: str = ""
    # This browser's sign-in (models.HrSession); an owner can end it.
    sid: str = ""

    @property
    def base_role(self) -> str:
        """The role from the Nezal account alone: owners, administrators and HR managers are HR admins."""
        return "admin" if self.role in MANAGERS or self.app_role == "manager" else "staff"

    @property
    def can_manage(self) -> bool:
        """Sees the HR screens of everyone (what they may change depends on the role)."""
        return (self.hr_role or self.base_role) in STAFF_ROLES

    def can(self, permission: str) -> bool:
        """people: employee records, leave, hiring, growth. pay: salaries, payroll, benefits.
        settings: the company's HR settings and roles. write: change anything at all (auditors cannot)."""
        return permission in PERMISSIONS.get(self.hr_role or self.base_role, ())


def _serializer(purpose: str) -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().secret_key, salt=f"hr-{purpose}")


# ---------- which business this address is for ----------

def business_slug(request: Request) -> str | None:
    """hr.kasha.localhost -> kasha"""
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
    cached = getattr(request.state, "person", None)
    if cached is not None:
        return cached
    person = unpack_session(request.cookies.get(SESSION_COOKIE))
    if person is None or person.org_slug != business_slug(request):
        raise HTTPException(status_code=401, detail={"code": "signed_out"})
    if person.sid and not session_alive(person):
        raise HTTPException(status_code=401, detail={"code": "session_ended"})
    person.hr_role = hr_role_of(person)
    request.state.person = person
    return person


SEEN_EVERY = 60  # seconds: last_seen is written at most this often


def session_alive(person: Person) -> bool:
    """False once an owner ended this sign-in; notes that the person is active (for "online")."""
    from datetime import datetime, timedelta, timezone

    from .db import tenant_session
    from .models import HrSession
    try:
        sid = UUID(person.sid)
    except ValueError:
        return False
    with tenant_session(person.org_id) as db:
        s = db.get(HrSession, sid)
        if s is None or s.ended_at is not None or s.user_id != person.user_id:
            return False
        now = datetime.now(timezone.utc)
        if s.last_seen < now - timedelta(seconds=SEEN_EVERY):
            s.last_seen = now
            db.commit()
    return True


def hr_role_of(person: Person) -> str:
    """Owners and administrators are always admin; others get the role HR gave them, else their account's."""
    if person.role in MANAGERS:
        return "admin"
    from sqlalchemy import select

    from .db import tenant_session
    from .models import HrRole
    with tenant_session(person.org_id) as db:
        row = db.scalar(select(HrRole.role).where(HrRole.org_id == person.org_id, HrRole.email == person.email.lower()))
    return row or person.base_role


def is_pay_path(path: str) -> bool:
    if path.startswith(PAY_PATHS):
        return True
    parts = path.split("/")  # /api/employees/<id>/contracts
    return len(parts) >= 5 and parts[2] == "employees" and parts[4] in ("contracts", "pay-history", "final-pay")


def check_area(person: Person, method: str, path: str) -> None:
    """What each HR role may reach. Reading is GET; anything else changes something."""
    reading = method in ("GET", "HEAD")
    if not reading and not person.can("write"):
        raise HTTPException(status_code=403, detail={"code": "read_only"})
    if is_pay_path(path):
        if not person.can("read_pay") or (not reading and not person.can("pay")):
            raise HTTPException(status_code=403, detail={"code": "no_pay_access"})
        return
    if path.startswith(SETTINGS_PATHS) and not reading and not person.can("settings"):
        raise HTTPException(status_code=403, detail={"code": "admins_only"})
    if not reading and not person.can("people"):
        raise HTTPException(status_code=403, detail={"code": "no_people_access"})


def manager(request: Request) -> Person:
    person = current_person(request)
    if not person.can_manage:
        raise HTTPException(status_code=403, detail={"code": "managers_only"})
    check_area(person, request.method, request.url.path)
    return person


def set_cookie(response, name: str, value: str, max_age: int, http_only: bool = True) -> None:
    response.set_cookie(name, value, max_age=max_age, httponly=http_only, samesite="lax",
                        secure=get_settings().cookie_secure, path="/")
