"""Calendar reminders on a person's devices even when Nezal is closed (Web Push, signed with Nezal's key pair)."""

import base64
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import PushDevice


def enabled() -> bool:
    s = get_settings()
    return bool(s.push_public_key and s.push_private_key)


def new_keys() -> tuple[str, str]:
    """A new key pair: (public for browsers, private for the server), both base64url."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    raw = key.private_numbers().private_value.to_bytes(32, "big")
    public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    return b64(public), b64(raw)


def send(db: Session, user_id, title: str, body: str, url: str) -> int:
    """To every device of this person; devices the push service no longer knows are forgotten. Returns how many."""
    if not enabled():
        return 0
    from pywebpush import WebPushException, webpush

    s = get_settings()
    sent = 0
    for d in db.scalars(select(PushDevice).where(PushDevice.user_id == user_id)).all():
        try:
            webpush(subscription_info={"endpoint": d.endpoint, "keys": {"p256dh": d.p256dh, "auth": d.auth}},
                    data=json.dumps({"title": title, "body": body, "url": url}), vapid_private_key=s.push_private_key,
                    vapid_claims={"sub": s.push_contact}, ttl=900, timeout=10)
            sent += 1
        except WebPushException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):
                db.delete(d)
    return sent
