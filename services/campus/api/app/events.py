"""Events between Nezal applications, through RabbitMQ.

A change and the event that tells the other applications about it are saved in the same database transaction
(the outbox), so neither happens without the other. The events worker (python -m app.cli events) sends saved
events to the exchange "nezal.events" and handles the events this application listens to, each one once:
an event's id is kept when it is handled, in the same transaction as what the handler changed, and an event
that arrives again is ignored. Without CAMPUS_RABBITMQ_URL the worker waits and events wait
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


# ---------- fees, for Nezal Finance ----------
# Every fee invoice issued or cancelled, payment confirmed, and scholarship, discount, waiver or extra charge is told,
# from wherever in the app it happens (watched as the changes are saved).

def _student(db: Session, student_id) -> dict:
    from .models import Student

    with db.no_autoflush:
        s = db.get(Student, student_id)
    return {"student_id": str(student_id), "reg_number": s.reg_number if s else None,
            "student": f"{s.first_name} {s.last_name}".strip() if s else None, "email": (s.email or None) if s else None}


def _whole(value) -> int:
    return int(round(float(value or 0)))


def _changed_to(obj, attr: str, value: str) -> bool:
    from sqlalchemy import inspect

    hist = inspect(obj).attrs[attr].history
    return bool(hist.added) and hist.added[0] == value and (not hist.deleted or hist.deleted[0] != value)


def _watch_fees(db: Session, _context, _instances) -> None:
    from .models import Adjustment, Invoice, Payment

    for obj in list(db.new) + list(db.dirty):
        new = obj in db.new
        if isinstance(obj, Invoice):
            if new and obj.status == "issued":
                record(db, "campus.fee.invoiced", obj.org_id, invoice_id=obj.id, number=obj.number, total=_whole(obj.total),
                       due_on=obj.due_on, **_student(db, obj.student_id))
            elif not new and _changed_to(obj, "status", "cancelled"):
                record(db, "campus.fee.cancelled", obj.org_id, invoice_id=obj.id, number=obj.number, total=_whole(obj.total),
                       **_student(db, obj.student_id))
        elif isinstance(obj, Payment):
            if obj.status == "confirmed" and (new or _changed_to(obj, "status", "confirmed")):
                record(db, "campus.fee.paid", obj.org_id, payment_id=obj.id, amount=_whole(obj.amount), method=obj.method,
                       reference=obj.reference, receipt=obj.receipt_number, paid_on=obj.paid_on, **_student(db, obj.student_id))
        elif isinstance(obj, Adjustment) and new:
            record(db, "campus.fee.adjusted", obj.org_id, adjustment_id=obj.id, kind=obj.kind, amount=_whole(obj.amount),
                   reason=obj.reason, **_student(db, obj.student_id))


def watch() -> None:
    from sqlalchemy import event as sa_event

    from .db import SessionLocal

    if not sa_event.contains(SessionLocal, "before_flush", _watch_fees):
        sa_event.listen(SessionLocal, "before_flush", _watch_fees)


watch()


@handles("identity.company.changed")
def _company(event: dict, db: Session) -> None:
    """The company profile, kept in the Nezal account: the school's name on letters and statements, and its time zone."""
    from .models import Business

    b = db.get(Business, uuid.UUID(event["org_id"]))
    if b is None:
        return
    d = event["data"]
    b.name = (d.get("name") or b.name)[:160]
    if d.get("timezone"):
        b.timezone = str(d["timezone"])[:40]
