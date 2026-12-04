"""Signed tokens for Nezal products (OpenID Connect, RS256).

The private key never leaves this service. Products check tokens with the public key
published at /jwks.json, so they never need to call us on each request.
"""

import base64
import hashlib
import os
import uuid
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from .config import get_settings
from .models import utcnow


@lru_cache
def _private_key():
    path = Path(get_settings().signing_key_path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(pem)
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@lru_cache
def key_id() -> str:
    der = _private_key().public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return hashlib.sha256(der).hexdigest()[:16]


def jwks() -> dict:
    numbers = _private_key().public_key().public_numbers()
    to_bytes = lambda n: n.to_bytes((n.bit_length() + 7) // 8, "big")  # noqa: E731
    return {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": key_id(),
                "n": _b64(to_bytes(numbers.n)),
                "e": _b64(to_bytes(numbers.e)),
            }
        ]
    }


def _sign(claims: dict) -> str:
    return jwt.encode(claims, _private_key(), algorithm="RS256", headers={"kid": key_id()})


def issuer() -> str:
    return get_settings().public_url


def access_token(*, user, organization, role: str, application_code: str, client_id: str,
                 app_role: str = "staff", my_apps: list[str] | None = None, auth_time=None) -> tuple[str, int]:
    lifetime = get_settings().access_token_minutes * 60
    now = utcnow()
    claims = {
        "iss": issuer(),
        "sub": str(user.id),
        "aud": application_code,
        "azp": client_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=lifetime)).timestamp()),
        "jti": str(uuid.uuid4()),
        "org": str(organization.id),
        "org_slug": organization.slug,
        "org_name": organization.name,
        "role": role,
        "app_role": app_role,  # manager or staff, in this application
        "apps": organization.current_applications(now),
        # The applications this person may open in this business: the application switcher shows these.
        "my_apps": my_apps if my_apps is not None else [application_code],
        # Whether the company pays for this application (not on a trial, not behind on payment).
        "paid": organization.paid_for(application_code, now),
        "name": user.full_name,
        "email": user.email,
        "locale": user.locale,
    }
    if auth_time is not None:
        claims["auth_time"] = int(auth_time.timestamp())  # when the password was last typed
    return _sign(claims), lifetime


def id_token(*, user, organization, client_id: str, nonce: str | None) -> str:
    now = utcnow()
    claims = {
        "iss": issuer(),
        "sub": str(user.id),
        "aud": client_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=get_settings().access_token_minutes)).timestamp()),
        "name": user.full_name,
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "locale": user.locale,
        "org": str(organization.id),
        "org_slug": organization.slug,
    }
    if nonce:
        claims["nonce"] = nonce
    return _sign(claims)


def read_access_token(token: str) -> dict:
    """Check an access token we issued (used by /userinfo). Raises jwt.InvalidTokenError."""
    return jwt.decode(
        token,
        _private_key().public_key(),
        algorithms=["RS256"],
        issuer=issuer(),
        options={"verify_aud": False, "require": ["exp", "iss", "sub", "aud"]},
    )


def pkce_matches(verifier: str, challenge: str) -> bool:
    if not 43 <= len(verifier) <= 128:
        return False
    digest = _b64(hashlib.sha256(verifier.encode()).digest())
    return digest == challenge
