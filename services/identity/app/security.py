"""Passwords, one-time codes, random tokens and signed cookies.

No cryptography is written here: Argon2 (argon2-cffi), HMAC-SHA256 (hashlib/hmac),
the OS random source (secrets) and itsdangerous do the work.
"""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from itsdangerous import BadSignature, URLSafeTimedSerializer

from .config import get_settings

_hasher = PasswordHasher()
# Used when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = _hasher.hash("nezal-dummy-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


def hash_secret(value: str) -> str:
    """Keyed hash for codes and tokens: a stolen database copy cannot be used to sign in."""
    key = get_settings().secret_key.encode()
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a, b)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _serializer(purpose: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt=f"nezal-identity:{purpose}")


def sign(purpose: str, data: dict) -> str:
    return _serializer(purpose).dumps(data)


def unsign(purpose: str, value: str | None, max_age_seconds: int) -> dict | None:
    if not value:
        return None
    try:
        return _serializer(purpose).loads(value, max_age=max_age_seconds)
    except BadSignature:
        return None
