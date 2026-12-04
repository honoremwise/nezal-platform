"""Events between Nezal applications, through RabbitMQ.

A change and the event that tells the other applications about it are saved in the same database transaction
(the outbox), so neither happens without the other. The events worker (python -m app.cli events) sends saved
events to the exchange "nezal.events" and handles the events this application listens to, each one once:
an event's id is kept when it is handled, in the same transaction as what the handler changed, and an event
that arrives again is ignored. Without DESK_RABBITMQ_URL the worker waits and events wait
in the outbox.
"""

import json
import logging
import time
import uuid
from collections.abc import Callable
from datetime import date, datetime

from sqlalchemy import select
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
    from .db import tenant_session

    return tenant_session("")  # the outbox is not limited to one business


def session_for_event(org_id: str | None) -> Session:
    from .db import tenant_session

    return tenant_session(org_id or "")


@handles("identity.company.changed")
def _company(event: dict, db: Session) -> None:
    """The company profile, kept in the Nezal account: its name, and its email as the support address if none is set."""
    from .models import Business

    b = db.get(Business, uuid.UUID(event["org_id"]))
    if b is None:
        return
    d = event["data"]
    b.name = (d.get("name") or b.name)[:160]
    b.support_email = b.support_email or d.get("email")


# ---------- shared data: suppliers ----------
# Suppliers kept here are the vendors of Nezal Finance (no typing them twice).

SUPPLIER_FIELDS = ("name", "kind", "bank_name", "account_number", "momo_number", "tin", "phone", "email", "is_active")


def _watch(db: Session, _context, _instances) -> None:
    from .models import Supplier

    from .models import FundingAccount, Ticket

    touched = db.info.setdefault("funds_touched", set())
    for obj in list(db.deleted):
        if isinstance(obj, FundingAccount):
            record(db, "desk.fund.changed", obj.org_id, fund_id=obj.id, name=obj.name, removed=True)
    for obj in list(db.new) + list(db.dirty):
        if isinstance(obj, FundingAccount) and _changed(db, obj, FUND_FIELDS):
            obj.id = obj.id or uuid.uuid4()
            touched.add((obj.org_id, obj.id))
        elif isinstance(obj, Ticket) and _changed(db, obj, ("status", "payment", "answers")):
            for a in obj.answers or []:
                if isinstance(a, dict) and a.get("kind") == "account" and a.get("ref"):
                    try:
                        touched.add((obj.org_id, uuid.UUID(str(a["ref"]))))
                    except ValueError:
                        pass
    for obj in list(db.new) + list(db.dirty):
        if isinstance(obj, Supplier) and obj.kind == "supplier" and _changed(db, obj, SUPPLIER_FIELDS):
            obj.id = obj.id or uuid.uuid4()
            pay_to = " ".join(x for x in (obj.bank_name, obj.account_number) if x) or (f"MoMo {obj.momo_number}" if obj.momo_number else None)
            record(db, "desk.supplier.changed", obj.org_id, supplier_id=obj.id, name=obj.name, tin=obj.tin, phone=obj.phone,
                   email=obj.email, pay_to=pay_to, active=bool(obj.is_active))


def _changed(db: Session, obj, fields: tuple[str, ...]) -> bool:
    """New, or one of these fields changed in this save."""
    from sqlalchemy import inspect

    if obj in db.new:
        return True
    state = inspect(obj)
    return any(state.attrs[f].history.has_changes() for f in fields)


FUND_FIELDS = ("name", "number", "currency", "budget", "budget_year", "is_active")


def _tell_funds(db: Session, _context) -> None:
    """After the save (so spending counts it): each source of funds touched, with its budget, spent and committed."""
    from .models import FundingAccount
    from .routes.payees import spending

    touched = db.info.pop("funds_touched", set())
    for org_id, fund_id in touched:
        a = db.get(FundingAccount, fund_id)
        if a is None or a.org_id != org_id:
            continue
        use = spending(db, a)
        record(db, "desk.fund.changed", a.org_id, fund_id=a.id, name=a.name, number=a.number, currency=a.currency,
               budget=a.budget, year=a.budget_year, spent=use["spent"], committed=use["committed"], active=a.is_active)


def watch() -> None:
    from sqlalchemy import event as sa_event

    from .db import SessionLocal

    if not sa_event.contains(SessionLocal, "before_flush", _watch):
        sa_event.listen(SessionLocal, "before_flush", _watch)
    if not sa_event.contains(SessionLocal, "after_flush_postexec", _tell_funds):
        sa_event.listen(SessionLocal, "after_flush_postexec", _tell_funds)  # the event is saved by the next flush


watch()


@handles("hr.employee.changed")
def _employee(event: dict, db: Session) -> None:
    """An employee from Nezal HR is a beneficiary here: paid (reimbursed, advanced) without typing their details again.
    Found by the link, else by email; a leaver is kept for history but no longer offered."""
    from sqlalchemy import func

    from .models import Business, Supplier

    org_id = uuid.UUID(event["org_id"])
    if db.get(Business, org_id) is None:
        return
    d = event["data"]
    link = f"hr:{d['employee_id']}"
    s = db.scalar(select(Supplier).where(Supplier.org_id == org_id, Supplier.linked == link))
    if s is None and d.get("email"):
        s = db.scalar(select(Supplier).where(Supplier.org_id == org_id, Supplier.kind == "beneficiary",
                                             func.lower(Supplier.email) == d["email"], Supplier.linked.is_(None)))
    if s is None:
        if not d.get("active", True):
            return
        s = Supplier(org_id=org_id, kind="beneficiary", name=d["name"][:160], is_active=True)
        db.add(s)
    s.linked, s.kind, s.name = link, "beneficiary", (d.get("name") or s.name)[:160]
    s.email, s.phone, s.tin = d.get("email") or s.email, (d.get("phone") or s.phone or "")[:30] or None, (d.get("tin") or s.tin or "")[:30] or None
    s.bank_name, s.account_number = (d.get("bank_name") or "")[:120] or None, (d.get("bank_account") or "")[:60] or None
    s.momo_number = (d.get("momo_number") or "")[:20] or None
    s.is_active = bool(d.get("active", True))
    s.notes = s.notes or "From Nezal HR: details change there."


@handles("finance.fund_budget.changed")
def _fund_budget(event: dict, db: Session) -> None:
    """A source of funds' budget changed in Nezal Finance: the same budget here (requests warn when it runs out)."""
    from .models import FundingAccount
    from .service import audit

    d = event["data"]
    a = db.get(FundingAccount, uuid.UUID(d["fund_id"]))
    if a is None or str(a.org_id) != event["org_id"]:
        return
    if (a.budget, a.budget_year) != (d.get("budget"), d.get("year")):
        a.budget, a.budget_year = d.get("budget"), d.get("year")
        audit(db, a.org_id, d.get("by") or "", "Nezal Finance", "account.saved", a.name, budget=a.budget, budget_year=a.budget_year)
