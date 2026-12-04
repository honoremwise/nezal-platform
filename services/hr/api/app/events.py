"""Events between Nezal applications, through RabbitMQ.

A change and the event that tells the other applications about it are saved in the same database transaction
(the outbox), so neither happens without the other. The events worker (python -m app.cli events) sends saved
events to the exchange "nezal.events" and handles the events this application listens to, each one once:
an event's id is kept when it is handled, in the same transaction as what the handler changed, and an event
that arrives again is ignored. Without HR_RABBITMQ_URL the worker waits and events wait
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


def tell_left(db: Session, employee) -> None:
    """The employee left: the other applications stop their access (Nezal POS tills first)."""
    record(db, "hr.employee.left", employee.org_id, employee_id=employee.id, email=(employee.email or "").lower() or None,
           left_on=employee.left_on)


TAX_CODES = ("paye", "federal_income_tax")  # income tax; the other taxes on a payslip are social security


def payroll_totals(run) -> dict:
    """A payroll's money, as the books need it: wages, the employer's charges, income tax, social security (the
    employee's and the employer's), other deductions (loans, advances) and net pay. gross + employer = tax + social +
    other + net."""
    t = {"gross": 0, "employer": 0, "tax": 0, "social": 0, "other": 0, "net": 0}
    for s in run.slips:
        t["gross"] += s.gross
        t["net"] += s.net
        for line in s.lines or []:
            amount = int(line.get("amount") or 0)
            if line["kind"] == "employer":
                t["employer"] += amount
                t["social"] += amount
            elif line["kind"] == "tax":
                t["tax" if line["code"] in TAX_CODES else "social"] += amount
            elif line["kind"] == "deduction":
                t["other"] += amount
    return t


def tell_payroll(db: Session, run, kind: str) -> None:
    """For Nezal Finance: a payroll approved (its cost and what is owed: tax, social security, net pay), or paid."""
    record(db, f"hr.payroll.{kind}", run.org_id, run_id=run.id, group=run.pay_group.name,
           period_start=run.period_start, period_end=run.period_end, currency=run.pay_group.currency,
           people=len(run.slips), paid_at=run.paid_at, **payroll_totals(run))


@handles("pos.shift.closed")
def _shift_closed(event: dict, db: Session) -> None:
    """A cashier closed a shift in Nezal POS: the day counts as worked in attendance (matched by email). A day
    already marked keeps its status; the shift only widens its times."""
    from .models import Attendance, Employee
    from .routes.api import TIMEZONE

    data, org_id = event["data"], uuid.UUID(event["org_id"])
    email = (data.get("email") or "").strip().lower()
    if not email:
        return
    employee = db.scalar(select(Employee).where(Employee.org_id == org_id, Employee.status == "active",
                                                func.lower(Employee.email) == email))
    if employee is None:
        return
    opened = datetime.fromisoformat(data["opened_at"]).astimezone(TIMEZONE)
    closed = datetime.fromisoformat(data["closed_at"]).astimezone(TIMEZONE)
    check_in = opened.time().replace(second=0, microsecond=0)
    check_out = closed.time().replace(second=0, microsecond=0) if closed.date() == opened.date() else None
    day = db.scalar(select(Attendance).where(Attendance.employee_id == employee.id, Attendance.day == opened.date()))
    if day is None:
        db.add(Attendance(org_id=org_id, employee_id=employee.id, day=opened.date(), status="present",
                          check_in=check_in, check_out=check_out, user_name="Nezal POS",
                          note=f"POS shift at {data.get('branch') or 'the shop'}"[:200]))
        return
    if day.status in ("absent", "off"):
        return  # decided by a person: left as it is
    if day.check_in is None or check_in < day.check_in:
        day.check_in = check_in
    if check_out is not None and (day.check_out is None or check_out > day.check_out):
        day.check_out = check_out


@handles("identity.company.changed")
def _company(event: dict, db: Session) -> None:
    """The company profile, kept in the Nezal account: the name, and the address, TIN, phone and email on payslips."""
    from .models import Business

    b = db.get(Business, uuid.UUID(event["org_id"]))
    if b is None:
        return
    d = event["data"]
    b.name = d.get("name") or b.name
    design = dict(b.payslip_design or {})
    for key, most in (("address", 160), ("tin", 20), ("phone", 40), ("email", 120)):  # the payslip design's limits
        if key in d:
            design[key] = str(d[key])[:most] if d[key] else None
    b.payslip_design = design


# ---------- shared data: people ----------
# An employee's name, contacts and payment details, for the other applications (Service Desk pays them as a
# beneficiary without typing them again). Sent whenever one of these changes.

PERSON_FIELDS = ("first_name", "last_name", "email", "phone", "tin", "bank_name", "bank_account", "momo_number", "status")


def _watch(db: Session, _context, _instances) -> None:
    from .models import Employee

    for obj in list(db.new) + list(db.dirty):
        if isinstance(obj, Employee) and _changed(db, obj, PERSON_FIELDS):
            obj.id = obj.id or uuid.uuid4()
            record(db, "hr.employee.changed", obj.org_id, employee_id=obj.id, name=f"{obj.first_name} {obj.last_name}".strip(),
                   email=(obj.email or "").lower() or None, phone=obj.phone, tin=obj.tin, bank_name=obj.bank_name,
                   bank_account=obj.bank_account, momo_number=obj.momo_number, active=obj.status != "left")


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
