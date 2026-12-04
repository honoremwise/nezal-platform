"""Webhooks set up by the business (owners and administrators): where changes are sent, which ones, what was sent."""

import secrets
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import webhooks
from ..auth import Person, current_person
from ..models import WEBHOOK_EVENTS, Webhook, WebhookDelivery, utcnow
from ..service import audit, problem
from .api import bookkeeper, tenant_db, who

router = APIRouter(prefix="/api")


def _owners(person: Person) -> None:
    if person.role not in ("owner", "admin"):  # a write API key may manage them too (subscriptions by API)
        raise problem(403, "owners_only")


def hook_out(h: Webhook, secret: bool = False) -> dict:
    return {"id": str(h.id), "url": h.url, "events": h.events, "is_active": h.is_active, "failures": h.failures,
            "last_status": h.last_status, "last_sent_at": h.last_sent_at.isoformat() if h.last_sent_at else None,
            "created_by": h.created_by, "created_at": h.created_at.isoformat() if h.created_at else None,
            **({"secret": h.secret} if secret else {"secret_hint": h.secret[:6] + "…"})}


@router.get("/webhooks")
def hooks(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _owners(person)
    rows = db.scalars(select(Webhook).where(Webhook.org_id == person.org_id).order_by(Webhook.created_at)).all()
    return {"webhooks": [hook_out(h) for h in rows], "events": list(WEBHOOK_EVENTS)}


class HookIn(BaseModel):
    url: str = Field(min_length=10, max_length=500)
    events: list[str] = Field(default_factory=list, max_length=len(WEBHOOK_EVENTS))
    is_active: bool = True


def _apply(h: Webhook, data: HookIn) -> None:
    url = data.url.strip()
    if not webhooks.allowed_url(url):
        raise problem(422, "webhook_url", "url")
    unknown = [e for e in data.events if e not in WEBHOOK_EVENTS]
    if unknown:
        raise problem(422, "invalid", "events", unknown=unknown)
    h.url, h.events = url, webhooks.known(data.events)
    if data.is_active and not h.is_active:
        h.failures = 0
    h.is_active = data.is_active


@router.post("/webhooks", status_code=201)
def add_hook(data: HookIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """The secret is shown once, now: the receiver checks each request's signature with it."""
    _owners(person)
    if db.scalar(select(Webhook.id).where(Webhook.org_id == person.org_id).offset(19).limit(1)):
        raise problem(409, "too_many_webhooks")
    h = Webhook(org_id=person.org_id, secret="whsec_" + secrets.token_hex(24), created_by=who(person), failures=0, is_active=True)
    _apply(h, data)
    db.add(h)
    audit(db, person.org_id, person.email, who(person), "webhook.added", h.url)
    db.commit()
    return hook_out(h, secret=True)


def _hook(db: Session, person: Person, hook_id: uuid.UUID) -> Webhook:
    h = db.get(Webhook, hook_id)
    if h is None or h.org_id != person.org_id:
        raise problem(404, "not_found")
    return h


@router.put("/webhooks/{hook_id}")
def edit_hook(hook_id: uuid.UUID, data: HookIn, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    _owners(person)
    h = _hook(db, person, hook_id)
    _apply(h, data)
    audit(db, person.org_id, person.email, who(person), "webhook.changed", h.url, is_active=h.is_active)
    db.commit()
    return hook_out(h)


@router.delete("/webhooks/{hook_id}", status_code=204)
def remove_hook(hook_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    _owners(person)
    h = _hook(db, person, hook_id)
    audit(db, person.org_id, person.email, who(person), "webhook.removed", h.url)
    db.delete(h)
    db.commit()
    return Response(status_code=204)


@router.post("/webhooks/{hook_id}/secret")
def new_secret(hook_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A new secret (the old one stops working at once)."""
    _owners(person)
    h = _hook(db, person, hook_id)
    h.secret = "whsec_" + secrets.token_hex(24)
    audit(db, person.org_id, person.email, who(person), "webhook.secret", h.url)
    db.commit()
    return hook_out(h, secret=True)


@router.post("/webhooks/{hook_id}/test", status_code=202)
def test_hook(hook_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    """A "ping" event, sent within seconds."""
    _owners(person)
    h = _hook(db, person, hook_id)
    db.add(WebhookDelivery(org_id=person.org_id, webhook_id=h.id, event="ping", status="pending", attempts=0, next_try_at=utcnow(),
                           payload={"event": "ping", "at": utcnow().isoformat(), "resource": None, "summary": "Test from Nezal Finance",
                                    "data": {"by": who(person)}}))
    db.commit()
    return {"queued": True}


def delivery_out(d: WebhookDelivery) -> dict:
    return {"id": str(d.id), "event": d.event, "status": d.status, "attempts": d.attempts, "response_code": d.response_code,
            "error": d.error, "summary": (d.payload or {}).get("summary"), "created_at": d.created_at.isoformat(),
            "next_try_at": d.next_try_at.isoformat() if d.status == "pending" else None,
            "sent_at": d.sent_at.isoformat() if d.sent_at else None}


@router.get("/webhooks/{hook_id}/deliveries")
def deliveries(hook_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _owners(person)
    h = _hook(db, person, hook_id)
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.webhook_id == h.id, WebhookDelivery.org_id == person.org_id)
                      .order_by(WebhookDelivery.created_at.desc()).limit(100)).all()
    return [delivery_out(d) for d in rows]


@router.post("/webhooks/{hook_id}/deliveries/{delivery_id}/resend", status_code=202)
def resend(hook_id: uuid.UUID, delivery_id: uuid.UUID, person: Person = Depends(bookkeeper), db: Session = Depends(tenant_db)):
    _owners(person)
    h = _hook(db, person, hook_id)
    d = db.get(WebhookDelivery, delivery_id)
    if d is None or d.webhook_id != h.id or d.org_id != person.org_id:
        raise problem(404, "not_found")
    d.status, d.next_try_at, d.attempts = "pending", utcnow(), 0
    db.commit()
    return delivery_out(d)
