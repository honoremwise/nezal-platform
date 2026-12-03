"""Events between Nezal applications, through RabbitMQ.

A change and the event that tells the other applications about it are saved in the same database transaction
(the outbox), so neither happens without the other. The events worker (python -m app.cli events) sends saved
events to the exchange "nezal.events" and handles the events this application listens to, each one once:
an event's id is kept when it is handled, in the same transaction as what the handler changed, and an event
that arrives again is ignored. Without POS_RABBITMQ_URL the worker waits and events wait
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
    from .db import tenant_session

    return tenant_session("")  # the outbox is not limited to one business


def session_for_event(org_id: str | None) -> Session:
    from .db import tenant_session

    return tenant_session(org_id or "")


def shift_money(db: Session, shift) -> dict:
    """The shift's takings, as the books need them: sales with and without VAT, how they were paid (cash after change,
    mobile money, card, on account or by an insurer: to be received), the cost of what was sold, and the cash counted
    against what was expected."""
    from .models import Sale, SaleLine, SalePayment

    sales = db.scalars(select(Sale).where(Sale.shift_id == shift.id)).all()
    ids = [x.id for x in sales]
    by_method: dict[str, int] = {}
    for method, amount in db.execute(select(SalePayment.method, func.sum(SalePayment.amount))
                                     .where(SalePayment.sale_id.in_(ids or [uuid.uuid4()])).group_by(SalePayment.method)):
        by_method[method] = int(amount or 0)
    change = sum(x.change or 0 for x in sales)
    cost = db.scalar(select(func.coalesce(func.sum(SaleLine.unit_cost * SaleLine.quantity), 0))
                     .where(SaleLine.sale_id.in_(ids or [uuid.uuid4()]), SaleLine.unit_cost.is_not(None))) or 0
    total = sum(x.total for x in sales)
    return {"sales": len(sales), "total": total, "vat": sum(x.vat for x in sales), "cash": by_method.get("cash", 0) - change,
            "momo": by_method.get("momo", 0), "card": by_method.get("card", 0), "cost": int(cost),
            "expected_cash": shift.expected_cash, "counted_cash": shift.counted_cash}


def tell_shift_closed(db: Session, shift) -> None:
    """For Nezal HR: the cashier worked from opening to closing (attendance). For Nezal Finance: the shift's takings."""
    record(db, "pos.shift.closed", shift.org_id, shift_id=shift.id, user_id=shift.user_id,
           email=(shift.user_email or "").lower() or None, name=shift.user_name,
           branch=shift.branch.name if shift.branch else None, opened_at=shift.opened_at, closed_at=shift.closed_at,
           money=shift_money(db, shift))


@handles("identity.access.changed")
def _access_changed(event: dict, db: Session) -> None:
    """Someone's applications changed in their Nezal account: without POS, refused here at once."""
    from .models import Business, RevokedAccess

    org_id, data = uuid.UUID(event["org_id"]), event["data"]
    user_id = uuid.UUID(data["user_id"])
    if db.get(Business, org_id) is None:
        return  # this business has never opened Nezal POS
    revoked = db.get(RevokedAccess, (org_id, user_id))
    if "pos" in (data.get("applications") or []):
        if revoked is not None:
            db.delete(revoked)
    elif revoked is None:
        db.add(RevokedAccess(org_id=org_id, user_id=user_id))
    from .auth import forget_revoked

    forget_revoked(org_id, user_id)


@handles("identity.company.changed")
def _company(event: dict, db: Session) -> None:
    """The company profile, kept in the Nezal account: the name, TIN, address and phone on receipts."""
    from .models import Business

    b = db.get(Business, uuid.UUID(event["org_id"]))
    if b is None:
        return
    d = event["data"]
    b.name = (d.get("name") or b.name)[:160]
    for key, most in (("tin", 20), ("address", 200), ("phone", 32)):
        if key in d:
            setattr(b, key, str(d[key])[:most] if d[key] else None)


# ---------- shared data: customers and products ----------
# Customers and products kept here are the customers and items of Nezal Finance (no typing them twice).

CUSTOMER_FIELDS = ("name", "phone", "tin", "address", "is_active")
PRODUCT_FIELDS = ("name", "sku", "price", "price_includes_vat", "vat_class", "unit", "is_active")


def _watch(db: Session, _context, _instances) -> None:
    from .models import VAT_RATES, Customer, Product

    for obj in list(db.new) + list(db.dirty):
        if isinstance(obj, Customer) and _changed(db, obj, CUSTOMER_FIELDS):
            obj.id = obj.id or uuid.uuid4()
            record(db, "pos.customer.changed", obj.org_id, customer_id=obj.id, name=obj.name, phone=obj.phone, tin=obj.tin,
                   address=obj.address, active=obj.is_active is not False)
        elif isinstance(obj, Product) and _changed(db, obj, PRODUCT_FIELDS):
            obj.id = obj.id or uuid.uuid4()
            rate = VAT_RATES.get(obj.vat_class or "B", 0)  # the column defaults are not filled in before the first save
            price = obj.price or 0
            net = round(price * 100 / (100 + rate)) if obj.price_includes_vat is not False else price
            record(db, "pos.product.changed", obj.org_id, product_id=obj.id, name=obj.name, sku=obj.sku, unit=obj.unit or "piece",
                   price=net, vat=rate, active=obj.is_active is not False)


def _changed(db: Session, obj, fields: tuple[str, ...]) -> bool:
    """New, or one of these fields changed in this save."""
    from sqlalchemy import inspect

    if obj in db.new:
        return True
    state = inspect(obj)
    return any(state.attrs[f].history.has_changes() for f in fields)


def watch() -> None:
    from sqlalchemy import event as sa_event

    from .db import SessionLocal

    if not sa_event.contains(SessionLocal, "before_flush", _watch):
        sa_event.listen(SessionLocal, "before_flush", _watch)


watch()
