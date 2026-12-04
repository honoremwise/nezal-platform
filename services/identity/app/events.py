"""Events between Nezal applications, through RabbitMQ.

A change and the event that tells the other applications about it are saved in the same database transaction
(the outbox), so neither happens without the other. The events worker (python -m app.cli events) sends saved
events to the exchange "nezal.events" and handles the events this application listens to, each one once:
an event's id is kept when it is handled, in the same transaction as what the handler changed, and an event
that arrives again is ignored. Without IDENTITY_RABBITMQ_URL the worker waits and events wait
in the outbox.
"""

import json
import logging
import time
import uuid
from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import OutboxEvent, ProcessedEvent, utcnow

EXCHANGE = "nezal.events"
log = logging.getLogger("nezal.events")

# kind -> handler(event, db); the handler changes db, the worker commits it with the event's id.
HANDLERS: dict[str, Callable[[dict, Session], None]] = {}


def handles(kind: str):
    def register(fn):
        HANDLERS[kind] = fn
        return fn
    return register


def _plain(value):
    if isinstance(value, (uuid.UUID,)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v) for v in value]
    return value


def record(db: Session, kind: str, org_id, /, **data) -> None:
    """Saves an event with the change being made (sent when the transaction is committed)."""
    db.add(OutboxEvent(kind=kind, org_id=org_id, payload=_plain(data)))


def envelope(row: OutboxEvent) -> dict:
    return {"id": str(row.id), "kind": row.kind, "org_id": str(row.org_id) if row.org_id else None,
            "at": row.created_at.isoformat(), "data": row.payload}


def handle(event: dict) -> bool:
    """Handles one event, once. Returns False when it was not for us or was already handled."""
    fn = HANDLERS.get(event.get("kind", ""))
    if fn is None:
        return False
    event_id = uuid.UUID(event["id"])
    db = session_for_event(event.get("org_id"))
    try:
        if db.get(ProcessedEvent, event_id) is not None:
            return False
        fn(event, db)
        db.add(ProcessedEvent(id=event_id, kind=event["kind"]))
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def publish_pending(channel, limit: int = 100) -> int:
    """Sends saved events (oldest first) and marks them sent."""
    import pika

    db = system_session()
    try:
        rows = db.scalars(
            select(OutboxEvent).where(OutboxEvent.sent_at.is_(None)).order_by(OutboxEvent.created_at)
            .limit(limit).with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            channel.basic_publish(
                EXCHANGE, row.kind, json.dumps(envelope(row)).encode(),
                pika.BasicProperties(message_id=str(row.id), type=row.kind, content_type="application/json",
                                     delivery_mode=2),
                mandatory=False,
            )
            row.sent_at = utcnow()
        db.commit()
        return len(rows)
    finally:
        db.close()


def run(queue: str) -> None:
    """The events worker: send the outbox, handle what this application listens to. Reconnects by itself."""
    import pika

    url = get_settings().rabbitmq_url
    if not url:
        log.warning("events are off: no RabbitMQ address set; saved events wait in the outbox")
        while True:
            time.sleep(3600)
    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(url))
            channel = connection.channel()
            channel.exchange_declare(EXCHANGE, exchange_type="topic", durable=True)
            channel.confirm_delivery()
            channel.queue_declare(queue, durable=True)
            for kind in HANDLERS:
                channel.queue_bind(queue, EXCHANGE, routing_key=kind)
            channel.basic_qos(prefetch_count=10)

            def on_message(ch, method, _properties, body):
                try:
                    handle(json.loads(body))
                    ch.basic_ack(method.delivery_tag)
                except Exception:
                    log.exception("could not handle an event")
                    # Tried once more after a failure, then set aside (logged) so it cannot block the queue.
                    ch.basic_nack(method.delivery_tag, requeue=not method.redelivered)

            channel.basic_consume(queue, on_message)
            log.info("events worker connected")
            while True:
                publish_pending(channel)
                connection.process_data_events(time_limit=2)
        except Exception:
            log.exception("events worker lost the connection; trying again in 5 seconds")
            time.sleep(5)


# ---------- this application ----------

def system_session() -> Session:
    from .db import SessionLocal

    return SessionLocal()


def session_for_event(org_id: str | None) -> Session:
    return system_session()


def tell_access(db: Session, membership, removed: bool = False) -> None:
    """The applications this person may open in this business now (none when they were removed): Nezal POS
    refuses at once someone who lost it, even with a session still open."""
    from .models import Organization

    org = membership.organization or db.get(Organization, membership.organization_id)
    apps = [] if removed else [code for code in org.current_applications() if membership.allows(code)]
    from .models import User

    user = membership.user or db.get(User, membership.user_id)
    record(db, "identity.access.changed", membership.organization_id, user_id=membership.user_id, applications=apps,
           email=user.email if user else None, name=user.full_name if user else None, role=None if removed else membership.role,
           managed=[] if removed else sorted(membership.managed_codes()))


def tell_company(db: Session, org) -> None:
    """The company profile changed (or is shared for the first time): every application shows the same name, TIN,
    address, phone, email and how to pay, on its invoices, payslips and receipts. apps: those the company uses."""
    record(db, "identity.company.changed", org.id, slug=org.slug, name=org.name, tin=org.tin, address=org.billing_address,
           phone=org.phone, email=org.email, payment_details=org.payment_details, country=org.country, timezone=org.timezone,
           apps=org.current_applications())


@handles("hr.employee.left")
def _employee_left(event: dict, db: Session) -> None:
    """Someone left the business (Nezal HR): their access to its POS tills is taken away. Owners and
    administrators are changed by an owner on the team page, not by this."""
    from .models import Membership, User
    from .services import audit

    email = (event["data"].get("email") or "").strip().lower()
    if not email:
        return
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        return
    membership = db.scalar(select(Membership).where(Membership.user_id == user.id,
                                                    Membership.organization_id == uuid.UUID(event["org_id"])))
    if membership is None or membership.role != "member":
        return
    kept = [entry for entry in membership.applications.split(",") if entry and entry.split(":")[0] != "pos"]
    if ",".join(kept) != membership.applications:
        membership.applications = ",".join(kept)
        audit(db, None, "team.applications", membership.organization.slug, email=email,
              applications=membership.applications, reason="left the business (Nezal HR)")
    tell_access(db, membership)


# ---------- company details changed inside an application ----------
# An owner or administrator may also change the company details where they work (Finance settings, the payslip design
# in HR, the receipt settings in POS). The change comes here, to the Nezal account, and goes on to every application.

SHARED_COMPANY = {"tin": ("tin", 20), "address": ("billing_address", 300), "phone": ("phone", 30), "email": ("email", 254),
                  "payment_details": ("payment_details", 500)}


def _company_from_app(event: dict, db: Session) -> None:
    from .models import Membership, Organization, User
    from .services import audit

    d = event["data"]
    org = db.get(Organization, uuid.UUID(event["org_id"]))
    user = db.scalar(select(User).where(func.lower(User.email) == (d.get("by") or "").strip().lower()))
    if org is None or user is None:
        return
    member = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id))
    if member is None or member.role not in ("owner", "admin"):
        return  # only those who may change the company here
    changed = {}
    for key, (attr, most) in SHARED_COMPANY.items():
        if key in d:
            value = (str(d[key]).strip()[:most] or None) if d[key] is not None else None
            if key == "email" and value:
                value = value.lower()
            if getattr(org, attr) != value:
                setattr(org, attr, value)
                changed[key] = value
    if changed:
        audit(db, user, "team.company", org.slug, name=org.name, source=event["kind"].split(".")[0])
        tell_company(db, org)


for _kind in ("finance.company.changed", "hr.company.changed", "pos.company.changed"):
    handles(_kind)(_company_from_app)


def tell_group(db: Session, parent) -> None:
    """A company group changed: its parent company's applications (Nezal Finance) get the companies it consolidates."""
    from .models import Organization

    members = db.scalars(select(Organization).where(Organization.group_parent_id == parent.id).order_by(Organization.name)).all()
    record(db, "identity.group.changed", parent.id, parent_slug=parent.slug,
           members=[{"org_id": m.id, "slug": m.slug, "name": m.name} for m in members])
