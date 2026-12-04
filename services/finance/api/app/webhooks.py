"""Webhooks: other systems told about changes as they happen.

A business adds an address (https) and the events it wants. Each event is saved with the change that made it (same
transaction), then sent by the events worker as a POST with a JSON body:

    {"id": "...", "event": "invoice.approved", "at": "2026-12-04T09:30:00Z", "business": "sawa-city",
     "resource": "/api/invoices/<id>", "summary": "Invoice 12 · Kigali Heights", "data": {...}}

signed with the webhook's secret: header X-Nezal-Signature "t=<unix time>,v1=<hex HMAC-SHA256 of '<t>.<body>'>".
The receiver checks the signature and the time, then reads the resource with an API key for the full record.
An answer 2xx is a success; anything else is tried again after 1 minute, 5 minutes, 30 minutes, 2 hours, 12 hours,
then given up. A webhook that failed 50 times in a row is switched off (switched on again by the business).
Addresses inside private networks are refused (unless Nezal runs on a local machine).
"""

import hashlib
import hmac
import ipaddress
import json
import logging
import socket
import time
import uuid
from datetime import timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import WEBHOOK_EVENTS, Business, Webhook, WebhookDelivery, utcnow

log = logging.getLogger("nezal.webhooks")
RETRY = [timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=30), timedelta(hours=2), timedelta(hours=12)]
OFF_AFTER = 50


def _hooks(db: Session, org_id: uuid.UUID) -> list[Webhook]:
    """The business's active webhooks (looked up once per transaction)."""
    cache = db.info.setdefault("webhooks", {})
    if org_id not in cache:
        with db.no_autoflush:
            cache[org_id] = db.scalars(select(Webhook).where(Webhook.org_id == org_id, Webhook.is_active.is_(True))).all()
    return cache[org_id]


def emit(db: Session, org_id: uuid.UUID, event: str, resource: str | None, data: dict | None = None, summary: str = "") -> None:
    """Saved now, sent once the transaction is committed."""
    hooks = [h for h in _hooks(db, org_id) if not h.events or event in h.events or event == "ping"]
    if not hooks:
        return
    from .events import _plain

    body = {"event": event, "at": utcnow().isoformat(), "resource": resource, "summary": summary, "data": _plain(data or {})}
    for h in hooks:
        db.add(WebhookDelivery(org_id=org_id, webhook_id=h.id, event=event, payload=body, status="pending", attempts=0,
                               next_try_at=utcnow()))


def from_audit(db: Session, org_id: uuid.UUID, action: str, target: str, detail: dict) -> None:
    """Actions written to the audit log that are webhook events go out too (resource: detail "ref")."""
    if action in WEBHOOK_EVENTS:
        data = {k: v for k, v in detail.items() if k != "ref"}
        emit(db, org_id, action, detail.get("ref"), data, target)


def sign(secret: str, body: bytes, at: int | None = None) -> str:
    at = at or int(time.time())
    mac = hmac.new(secret.encode(), f"{at}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={at},v1={mac}"


def allowed_url(url: str) -> bool:
    """https, to an address on the internet (http and local addresses only when Nezal runs on a local machine)."""
    from .config import get_settings

    local = get_settings().base_domain in ("localhost",) or get_settings().base_domain.endswith(".localhost")
    u = urlparse(url)
    if u.scheme not in (("https", "http") if local else ("https",)) or not u.hostname:
        return False
    if local:
        return True
    try:
        addresses = {x[4][0] for x in socket.getaddrinfo(u.hostname, u.port or 443)}
    except OSError:
        return False
    for a in addresses:
        ip = ipaddress.ip_address(a.split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            return False
    return True


def _send(client, hook: Webhook, d: WebhookDelivery, slug: str) -> tuple[int | None, str | None]:
    body = json.dumps({"id": str(d.id), **d.payload, "business": slug}, separators=(",", ":")).encode()
    if not allowed_url(hook.url):
        return None, "address not allowed"
    try:
        r = client.post(hook.url, content=body, headers={"Content-Type": "application/json", "User-Agent": "Nezal-Webhooks/1",
                                                         "X-Nezal-Event": d.event, "X-Nezal-Delivery": str(d.id),
                                                         "X-Nezal-Signature": sign(hook.secret, body)})
        return r.status_code, None if 200 <= r.status_code < 300 else f"answered {r.status_code}"
    except Exception as e:  # the address could not be reached
        return None, str(e)[:300] or e.__class__.__name__


def deliver_pending(client=None, limit: int = 50) -> int:
    """Sends what is due (the events worker calls this every few seconds). Returns how many were tried."""
    import httpx

    from .db import tenant_session
    from .events import system_session

    own = client is None
    client = client or httpx.Client(timeout=10, follow_redirects=False)
    db = system_session()
    tried = 0
    try:
        rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.status == "pending", WebhookDelivery.next_try_at <= utcnow())
                          .order_by(WebhookDelivery.next_try_at).limit(limit).with_for_update(skip_locked=True)).all()
        for d in rows:
            tdb = tenant_session(d.org_id)
            try:
                hook = tdb.get(Webhook, d.webhook_id)
                b = tdb.get(Business, d.org_id)
                if hook is None or not hook.is_active:
                    d.status, d.error = "failed", "webhook switched off"
                    continue
                code, error = _send(client, hook, d, b.slug if b else "")
                tried += 1
                d.attempts += 1
                d.response_code, d.error = code, error
                hook.last_status, hook.last_sent_at = code, utcnow()
                if error is None:
                    d.status, d.sent_at, hook.failures = "sent", utcnow(), 0
                else:
                    hook.failures += 1
                    if hook.failures >= OFF_AFTER:
                        hook.is_active = False
                    if d.attempts > len(RETRY):
                        d.status = "failed"
                    else:
                        d.next_try_at = utcnow() + RETRY[d.attempts - 1]
                tdb.commit()
            finally:
                tdb.close()
        db.commit()
        return tried
    finally:
        db.close()
        if own:
            client.close()


def known(events: list[str]) -> list[str]:
    return [e for e in dict.fromkeys(events) if e in WEBHOOK_EVENTS]
