"""Authenticator apps (Google Authenticator, Microsoft Authenticator, Authy...): RFC 6238 codes, HMAC-SHA1, six
digits, a new one every 30 seconds. A code is accepted once (the time step used is kept), with one step of clock
drift either way. The secret is stored encrypted (AES-GCM) with a key derived from SECRET_KEY.
"""

import base64
import hashlib
import hmac
import os
import struct
from datetime import datetime
from urllib.parse import quote

import segno
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import get_settings

PERIOD = 30
DIGITS = 6


def new_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    text = secret.upper() + "=" * (-len(secret) % 8)
    return base64.b32decode(text)


def code(secret: str, step: int) -> str:
    digest = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def step_of(moment: datetime) -> int:
    return int(moment.timestamp()) // PERIOD


def verify(secret: str, typed: str, moment: datetime, last_step: int) -> int | None:
    """The time step the typed code matches, or None. Steps at or before last_step never match."""
    digits = "".join(ch for ch in typed if ch.isdigit())
    if len(digits) != DIGITS:
        return None
    now = step_of(moment)
    for step in (now - 1, now, now + 1):
        if step > last_step and hmac.compare_digest(code(secret, step), digits):
            return step
    return None


def uri(account: str, secret: str, issuer: str = "Nezal") -> str:
    return (f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={PERIOD}")


def qr_svg(text: str) -> str:
    """The QR code as inline SVG (no image request, so nothing outside the page sees the secret)."""
    return segno.make(text, error="m").svg_inline(scale=5, dark="#13203B", border=2)


def _aes() -> AESGCM:
    return AESGCM(hashlib.sha256(b"nezal-authenticator:" + get_settings().secret_key.encode()).digest())


def seal(secret: str) -> str:
    nonce = os.urandom(12)
    return base64.urlsafe_b64encode(nonce + _aes().encrypt(nonce, secret.encode(), None)).decode()


def open_sealed(sealed: str) -> str:
    raw = base64.urlsafe_b64decode(sealed.encode())
    return _aes().decrypt(raw[:12], raw[12:], None).decode()
