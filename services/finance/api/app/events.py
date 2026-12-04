"""Events between Nezal applications, through RabbitMQ.

A change and the event that tells the other applications about it are saved in the same database transaction
(the outbox), so neither happens without the other. The events worker (python -m app.cli events) sends saved
events to the exchange "nezal.events" and handles the events this application listens to, each one once:
an event's id is kept when it is handled, in the same transaction as what the handler changed, and an event
that arrives again is ignored. Without FINANCE_RABBITMQ_URL the worker waits and events wait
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
        log.warning("events are off: no RabbitMQ address set; saved events wait in the outbox (webhooks are still sent)")
        while True:
            _webhooks()
            time.sleep(5)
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
                _webhooks()
                connection.process_data_events(time_limit=2)
        except Exception:
            log.exception("events worker lost the connection; trying again in 5 seconds")
            time.sleep(5)


def _webhooks() -> None:
    """Webhooks due are sent by the same worker (an address that does not answer never stops the events)."""
    try:
        from . import webhooks

        webhooks.deliver_pending()
    except Exception:
        log.exception("could not send webhooks")


# ---------- this application ----------

def system_session() -> Session:
    from .db import tenant_session

    return tenant_session("")  # the outbox is not limited to one business


def session_for_event(org_id: str | None) -> Session:
    from .db import tenant_session

    return tenant_session(org_id or "")


# ---------- money from the other Nezal applications ----------
# Each event becomes one journal, once (its key is kept on the journal). A business that never opened Nezal Finance
# is left alone. Something dated in a closed period is booked on the first open day, with a note.

def _business(db: Session, event: dict):
    from .models import Business

    try:
        return db.get(Business, uuid.UUID(event.get("org_id") or ""))
    except ValueError:
        return None


def _day(value, b) -> tuple[date, str]:
    from datetime import timedelta

    day = date.fromisoformat(str(value)[:10]) if value else utcnow().date()
    if b.closed_until and day <= b.closed_until:
        return b.closed_until + timedelta(days=1), f" (dated {day.isoformat()}, books closed then)"
    return day, ""


def _account(db: Session, org_id, key: str, name: str | None = None, kind: str = "expense", detail: str = "expense"):
    """An account the books use by itself; made when the business does not have it yet."""
    from .models import Account
    from .service import next_code

    a = db.scalar(select(Account).where(Account.org_id == org_id, Account.key == key))
    if a is None:
        a = Account(org_id=org_id, code=next_code(db, org_id, kind), name=name or key, type=kind, detail=detail, key=key, is_active=True)
        db.add(a)
        db.flush()
    return a


def _money(db: Session, org_id, method: str | None, name: str | None = None):
    """The bank, mobile money or cash account money went through: the one of that name, else the one for the method."""
    from sqlalchemy import func

    from .models import Account

    if name:
        a = db.scalar(select(Account).where(Account.org_id == org_id, Account.detail.in_(("bank", "cash")),
                                            func.lower(Account.name) == name.strip().lower()))
        if a is not None:
            return a
        a = Account(org_id=org_id, code=_next(db, org_id), name=name.strip()[:120], type="asset",
                    detail="cash" if "cash" in name.lower() else "bank", is_active=True)
        db.add(a)
        db.flush()
        return a
    key = {"cash": "cash", "momo": "momo", "mobile_money": "momo"}.get(method or "", "bank")
    return _account(db, org_id, key, {"cash": "Cash", "momo": "Mobile money"}.get(key, "Main bank account"), "asset",
                    "cash" if key == "cash" else "bank")


def _next(db: Session, org_id) -> str:
    from .service import next_code

    return next_code(db, org_id, "asset")


def _contact(db: Session, org_id, name: str | None, kind: str):
    from sqlalchemy import func

    from .models import Contact

    if not name:
        return None
    c = db.scalar(select(Contact).where(Contact.org_id == org_id, func.lower(Contact.name) == name.strip().lower()))
    if c is None:
        c = Contact(org_id=org_id, kind=kind, name=name.strip()[:160], terms_days=30, is_active=True)
        db.add(c)
        db.flush()
    elif c.kind not in (kind, "both"):
        c.kind = "both"
    return c


def _book(db: Session, b, key: str, day, memo: str, lines: list[dict], source: str, contact=None, fund: str | None = None) -> None:
    from .models import Journal
    from .service import post

    if db.scalar(select(Journal.id).where(Journal.org_id == b.id, Journal.external_key == key)):
        return
    when, note = _day(day, b)
    j = post(db, b.id, when, (memo + note)[:300], lines, "Nezal (automatic)", source, contact_id=contact.id if contact else None,
             external_key=key)
    j.fund = fund


@handles("hr.payroll.approved")
def _payroll_approved(event: dict, db: Session) -> None:
    """Payroll approved in Nezal HR: its cost (wages, the employer's charges) and what is now owed (income tax,
    social security, other deductions, net pay)."""
    b, d = _business(db, event), event["data"]
    if b is None or d.get("currency", b.currency) != b.currency:
        return
    other = d["gross"] + d["employer"] - d["tax"] - d["social"] - d["net"]
    lines = [{"account": _account(db, b.id, "salaries", "Salaries and wages"), "debit": d["gross"], "description": "Wages"},
             {"account": _account(db, b.id, "employer_rssb", "Employer social security (RSSB)"), "debit": d["employer"],
              "description": "Employer's charges"},
             {"account": _account(db, b.id, "paye", "PAYE payable", "liability", "payroll"), "credit": d["tax"], "description": "Income tax (PAYE)"},
             {"account": _account(db, b.id, "rssb", "RSSB payable", "liability", "payroll"), "credit": d["social"],
              "description": "Social security (employee and employer)"},
             {"account": _account(db, b.id, "net_pay", "Net pay payable", "liability", "payroll"), "credit": d["net"], "description": "Net pay"}]
    if other:
        lines.append({"account": _account(db, b.id, "payroll_other", "Other payroll deductions", "liability", "payroll"),
                      **({"credit": other} if other > 0 else {"debit": -other}), "description": "Loans, advances and other deductions"})
    _book(db, b, f"hr.payroll.approved:{d['run_id']}", d.get("period_end"),
          f"Payroll {d.get('group') or ''} {str(d.get('period_start') or '')[:7]} ({d.get('people', 0)} people)", lines, "payroll")


@handles("hr.payroll.paid")
def _payroll_paid(event: dict, db: Session) -> None:
    """Payroll paid: net pay out of the main bank account."""
    b, d = _business(db, event), event["data"]
    if b is None or d.get("currency", b.currency) != b.currency or not d.get("net"):
        return
    _book(db, b, f"hr.payroll.paid:{d['run_id']}", d.get("paid_at"), f"Net pay paid: {d.get('group') or ''} {str(d.get('period_start') or '')[:7]}",
          [{"account": _account(db, b.id, "net_pay", "Net pay payable", "liability", "payroll"), "debit": d["net"]},
           {"account": _money(db, b.id, "bank"), "credit": d["net"]}], "payroll")


@handles("desk.payment.paid")
def _desk_paid(event: dict, db: Session) -> None:
    """A payment request paid from Nezal Service Desk: an expense, out of the account it was paid from (the request's
    source of funds when Finance has an account of that name, else the account for how it was paid)."""
    b, d = _business(db, event), event["data"]
    if b is None or d.get("currency", b.currency) != b.currency or not d.get("total"):
        return
    expense = _account(db, b.id, "other_expense", "Other expenses")
    vendor = _contact(db, b.id, d.get("payee"), "vendor")
    lines = [{"account": expense, "debit": int(x["amount"]), "description": str(x["description"])[:300]}
             for x in d.get("lines") or [] if int(x.get("amount") or 0) > 0]
    if sum(x["debit"] for x in lines) != d["total"]:
        lines = [{"account": expense, "debit": d["total"], "description": d.get("subject")}]
    link = f"desk:{d['fund_id']}" if d.get("fund_id") else None
    lines.append({"account": _fund_money(db, b.id, link, d.get("account"), d.get("method")), "credit": d["total"],
                  "description": d.get("reference")})
    _book(db, b, f"desk.payment.paid:{d['ticket_id']}", d.get("paid_on"),
          f"Payment request #{d.get('number')} · {d.get('payee') or ''}: {d.get('subject') or ''} ({d.get('reference') or ''})",
          lines, "desk", vendor, fund=link)


@handles("pos.shift.closed")
def _pos_shift(event: dict, db: Session) -> None:
    """A till closed in Nezal POS: the shift's sales and VAT, the money taken by cash, mobile money and card (the rest
    is to be received), the cost of what was sold, and any cash over or short."""
    b, d = _business(db, event), event["data"]
    m = d.get("money")
    if b is None or not m or not m.get("total"):
        return
    total, vat = int(m["total"]), int(m.get("vat") or 0)
    cash, momo, card = int(m.get("cash") or 0), int(m.get("momo") or 0), int(m.get("card") or 0)
    rest = total - cash - momo - card
    lines = [{"account": _money(db, b.id, "cash"), "debit": cash, "description": "Cash"},
             {"account": _money(db, b.id, "momo"), "debit": momo, "description": "Mobile money"},
             {"account": _money(db, b.id, "bank"), "debit": card, "description": "Card"},
             {"account": _account(db, b.id, "sales", "Sales", "income", "income"), "credit": total - vat, "description": f"{m.get('sales', 0)} sales"},
             {"account": _account(db, b.id, "vat_out", "VAT payable (output VAT)", "liability", "vat_out"), "credit": vat, "description": "VAT"}]
    if rest > 0:
        lines.append({"account": _account(db, b.id, "receivable", "Accounts receivable", "asset", "receivable"), "debit": rest,
                      "description": "On account and insurers"})
    elif rest < 0:
        lines.append({"account": _account(db, b.id, "pos_over", "Other income", "income", "other_income"), "credit": -rest})
    cost = int(m.get("cost") or 0)
    if cost:
        lines += [{"account": _account(db, b.id, "cogs", "Cost of goods sold", "expense", "cost_of_sales"), "debit": cost, "description": "Cost of what was sold"},
                  {"account": _account(db, b.id, "stock", "Stock", "asset", "current_asset"), "credit": cost}]
    diff = int(m.get("counted_cash") or 0) - int(m.get("expected_cash") or 0) if m.get("counted_cash") is not None and m.get("expected_cash") is not None else 0
    if diff:
        over = _account(db, b.id, "cash_over_short", "Cash over and short", "expense", "other_expense")
        lines += ([{"account": _money(db, b.id, "cash"), "debit": diff}, {"account": over, "credit": diff, "description": "Cash over"}] if diff > 0
                  else [{"account": over, "debit": -diff, "description": "Cash short"}, {"account": _money(db, b.id, "cash"), "credit": -diff}])
    _book(db, b, f"pos.shift.closed:{d['shift_id']}", d.get("closed_at"),
          f"POS takings · {d.get('branch') or 'shop'} · {d.get('name') or ''}", lines, "pos")


def _fees_income(db: Session, b):
    return _account(db, b.id, "tuition", "Tuition and fees", "income", "income")


@handles("campus.fee.invoiced")
def _fee_invoiced(event: dict, db: Session) -> None:
    """Fees invoiced to a student in Nezal Campus: owed to the school, and its income."""
    b, d = _business(db, event), event["data"]
    if b is None or not d.get("total"):
        return
    who = f"{d.get('student') or ''} ({d.get('reg_number') or ''})"
    _book(db, b, f"campus.fee.invoiced:{d['invoice_id']}", event.get("at"), f"Fees invoice {d.get('number')} · {who}",
          [{"account": _account(db, b.id, "receivable", "Accounts receivable", "asset", "receivable"), "debit": d["total"], "description": who},
           {"account": _fees_income(db, b), "credit": d["total"], "description": who}], "campus")


@handles("campus.fee.cancelled")
def _fee_cancelled(event: dict, db: Session) -> None:
    from .models import Journal
    from .service import reverse

    b, d = _business(db, event), event["data"]
    if b is None:
        return
    j = db.scalar(select(Journal).where(Journal.org_id == b.id, Journal.external_key == f"campus.fee.invoiced:{d['invoice_id']}"))
    if j is not None and j.reversed_by is None:
        when, _ = _day(event.get("at"), b)
        reverse(db, j, when, "Nezal (automatic)", f"Fees invoice {d.get('number')} cancelled")


@handles("campus.fee.paid")
def _fee_paid(event: dict, db: Session) -> None:
    """A student's payment confirmed in Nezal Campus: money in, less owed."""
    b, d = _business(db, event), event["data"]
    if b is None or not d.get("amount"):
        return
    who = f"{d.get('student') or ''} ({d.get('reg_number') or ''})"
    method = {"mobile_money": "momo", "cash": "cash"}.get(d.get("method") or "", "bank")
    _book(db, b, f"campus.fee.paid:{d['payment_id']}", d.get("paid_on"),
          f"Fees received{(' ' + d['receipt']) if d.get('receipt') else ''} · {who}",
          [{"account": _money(db, b.id, method), "debit": d["amount"], "description": d.get("reference")},
           {"account": _account(db, b.id, "receivable", "Accounts receivable", "asset", "receivable"), "credit": d["amount"], "description": who}],
          "campus")


@handles("campus.fee.adjusted")
def _fee_adjusted(event: dict, db: Session) -> None:
    """A scholarship, discount or waiver (less owed: its cost), or an extra charge (more owed: income)."""
    b, d = _business(db, event), event["data"]
    if b is None or not d.get("amount"):
        return
    who = f"{d.get('student') or ''} ({d.get('reg_number') or ''})"
    receivable = _account(db, b.id, "receivable", "Accounts receivable", "asset", "receivable")
    if d.get("kind") == "charge":
        lines = [{"account": receivable, "debit": d["amount"], "description": who}, {"account": _fees_income(db, b), "credit": d["amount"], "description": d.get("reason")}]
    else:
        lines = [{"account": _account(db, b.id, "scholarships", "Scholarships and discounts", "expense", "expense"), "debit": d["amount"],
                  "description": d.get("reason")}, {"account": receivable, "credit": d["amount"], "description": who}]
    _book(db, b, f"campus.fee.adjusted:{d['adjustment_id']}", event.get("at"), f"Fees {d.get('kind')} · {who}", lines, "campus")


# ---------- shared data ----------

@handles("identity.access.changed")
def _access(event: dict, db: Session) -> None:
    """Someone's applications or role changed in their Nezal account: who is emailed for approvals follows."""
    from .routes.signin import remember_member

    b, data = _business(db, event), event["data"]
    if b is None or not data.get("email"):
        return
    uses = "finance" in (data.get("applications") or [])
    remember_member(db, b.id, data["email"], data.get("name"), data.get("role"),
                    "manager" if "finance" in (data.get("managed") or []) else "staff", uses)


@handles("identity.company.changed")
def _company(event: dict, db: Session) -> None:
    """The company profile, kept in the Nezal account: shown on invoices. A company that has Nezal Finance gets its
    books ready (chart of accounts, VAT rates) even before its first visit."""
    from .models import Business
    from .service import starter

    d = event["data"]
    org_id = uuid.UUID(event["org_id"])
    b = db.get(Business, org_id)
    if b is None:
        if "finance" not in (d.get("apps") or []):
            return
        b = Business(id=org_id, slug=d["slug"][:32], name=d["name"][:160])
        db.add(b)
        db.flush()
    starter(db, org_id)
    b.slug, b.name = (d.get("slug") or b.slug)[:32], (d.get("name") or b.name)[:160]
    b.tin, b.address = (d.get("tin") or "")[:30] or None, (d.get("address") or "")[:300] or None
    b.phone, b.email = (d.get("phone") or "")[:30] or None, d.get("email")
    if d.get("payment_details"):
        b.invoice_note = d["payment_details"][:500]


# ---------- Nezal's own books ----------
# The subscriptions Nezal bills its client companies, in the Nezal Finance of Nezal's own company: an invoice to the
# client (a customer) when issued, its payment when confirmed, voided when cancelled.

def _platform_invoice(db: Session, b, invoice_id: str):
    from .models import Invoice, Journal

    j = db.scalar(select(Journal).where(Journal.org_id == b.id, Journal.external_key == f"identity.invoice.issued:{invoice_id}"))
    return db.get(Invoice, j.source_id) if j is not None and j.source_id else None


@handles("identity.invoice.issued")
def _subscription_invoiced(event: dict, db: Session) -> None:
    from decimal import Decimal

    from .models import Invoice, InvoiceLine, Journal
    from .service import due_after, post_invoice, totals

    b, d = _business(db, event), event["data"]
    if b is None or d.get("currency", b.currency) != b.currency or not d.get("total"):
        return
    if db.scalar(select(Journal.id).where(Journal.org_id == b.id, Journal.external_key == f"identity.invoice.issued:{d['invoice_id']}")):
        return
    client = _contact(db, b.id, d.get("client"), "customer")
    client.tin = client.tin or d.get("client_tin")
    client.email = client.email or d.get("client_email")
    client.address = client.address or d.get("client_address")
    income = _account(db, b.id, "subscriptions", "Subscriptions", "income", "income")
    day, _ = _day(d.get("issued_at"), b)
    due = date.fromisoformat(str(d.get("due_at"))[:10]) if d.get("due_at") else due_after(day, 7)
    b2 = db.scalar(select(type(b)).where(type(b).id == b.id).with_for_update())
    b2.invoice_seq += 1
    inv = Invoice(org_id=b.id, number=b2.invoice_seq, contact_id=client.id, contact=client, date=day, due_date=max(due, day),
                  status="open", paid=0, reference=d.get("number"), created_by="Nezal (automatic)")
    for i, x in enumerate(d.get("lines") or [{"description": "Nezal subscription", "amount": d["total"]}]):
        inv.lines.append(InvoiceLine(org_id=b.id, position=i, description=str(x["description"])[:300], quantity=Decimal(1),
                                     unit_price=int(x["amount"]), account_id=income.id, amount=int(x["amount"]), tax=0))
    totals(inv)
    db.add(inv)
    db.flush()
    j = post_invoice(db, inv, "Nezal (automatic)")
    j.external_key = f"identity.invoice.issued:{d['invoice_id']}"


@handles("identity.invoice.paid")
def _subscription_paid(event: dict, db: Session) -> None:
    from .models import Payment
    from .service import post, settle

    b, d = _business(db, event), event["data"]
    if b is None:
        return
    inv = _platform_invoice(db, b, d["invoice_id"])
    if inv is None or inv.status != "open" or inv.total - inv.paid <= 0:
        return
    day, _ = _day(d.get("paid_at"), b)
    bank = _money(db, b.id, "bank")
    amount = inv.total - inv.paid
    p = Payment(org_id=b.id, kind="received", date=max(day, inv.date), contact_id=inv.contact_id, invoice_id=inv.id, account_id=bank.id,
                amount=amount, method="bank", reference=(d.get("reference") or None) and d["reference"][:80], created_by="Nezal (automatic)")
    db.add(p)
    db.flush()
    p.journal_id = post(db, b.id, p.date, f"Payment for invoice {inv.number} · {inv.contact.name}",
                        [{"account": bank, "debit": amount}, {"account": _account(db, b.id, "receivable", "Accounts receivable", "asset", "receivable"),
                                                               "credit": amount}], "Nezal (automatic)", "payment", p.id, inv.contact_id,
                        external_key=f"identity.invoice.paid:{d['invoice_id']}").id
    inv.paid += amount
    inv.base_paid = (inv.base_paid or 0) + amount
    settle(inv)


@handles("identity.invoice.voided")
def _subscription_voided(event: dict, db: Session) -> None:
    from .models import Journal, Payment
    from .service import reverse

    b, d = _business(db, event), event["data"]
    if b is None:
        return
    inv = _platform_invoice(db, b, d["invoice_id"])
    if inv is None or inv.status == "void":
        return
    day, _ = _day(None, b)
    for p in db.scalars(select(Payment).where(Payment.invoice_id == inv.id)):
        if p.journal_id:
            reverse(db, db.get(Journal, p.journal_id), day, "Nezal (automatic)", f"Void payment of invoice {inv.number}")
    if inv.journal_id:
        reverse(db, db.get(Journal, inv.journal_id), day, "Nezal (automatic)", f"Void invoice {inv.number} (cancelled in Nezal billing)")
    inv.status, inv.paid, inv.base_paid = "void", 0, 0


# ---------- shared data: customers, vendors, products ----------
# Kept in the application where they are used every day (Service Desk's suppliers, the till's customers and products)
# and shared here, linked to where they came from, so nobody types them twice. Found by the link, else by name.

def _linked_contact(db: Session, org_id, link: str, name: str, kind: str):
    from sqlalchemy import func

    from .models import Contact

    c = db.scalar(select(Contact).where(Contact.org_id == org_id, Contact.linked == link))
    if c is None:
        c = db.scalar(select(Contact).where(Contact.org_id == org_id, Contact.linked.is_(None),
                                            func.lower(Contact.name) == name.strip().lower()))
    if c is None:
        c = Contact(org_id=org_id, kind=kind, name=name.strip()[:160], terms_days=30, is_active=True)
        db.add(c)
    elif c.kind not in (kind, "both"):
        c.kind = "both"
    c.linked, c.name = link, name.strip()[:160]
    return c


def _shared_contact(event: dict, db: Session, link: str, kind: str) -> None:
    b, d = _business(db, event), event["data"]
    if b is None or not (d.get("name") or "").strip():
        return
    c = _linked_contact(db, b.id, link, d["name"], kind)
    for key, most in (("tin", 30), ("phone", 30), ("email", 254), ("address", 300)):
        if d.get(key):
            setattr(c, key, str(d[key])[:most])
    if d.get("pay_to") and kind == "vendor":
        c.notes = c.notes or f"Pay to: {d['pay_to']}"[:500]
    c.is_active = bool(d.get("active", True))


@handles("desk.supplier.changed")
def _desk_supplier(event: dict, db: Session) -> None:
    _shared_contact(event, db, f"desk:{event['data']['supplier_id']}", "vendor")


@handles("pos.customer.changed")
def _pos_customer(event: dict, db: Session) -> None:
    _shared_contact(event, db, f"pos:{event['data']['customer_id']}", "customer")


@handles("pos.product.changed")
def _pos_product(event: dict, db: Session) -> None:
    """A product sold at the till is an item here (price without VAT, its VAT rate, sales income)."""
    from sqlalchemy import func

    from .models import Item, TaxRate

    b, d = _business(db, event), event["data"]
    if b is None or not (d.get("name") or "").strip():
        return
    link = f"pos:{d['product_id']}"
    item = db.scalar(select(Item).where(Item.org_id == b.id, Item.linked == link))
    if item is None:
        item = db.scalar(select(Item).where(Item.org_id == b.id, Item.linked.is_(None), func.lower(Item.name) == d["name"].strip().lower()))
    if item is None:
        item = Item(org_id=b.id, name=d["name"].strip()[:160], kind="product", is_active=True)
        db.add(item)
    item.linked, item.name, item.kind = link, d["name"].strip()[:160], "product"
    if d.get("price") is not None:
        item.sale_price = int(d["price"])
    item.description = (f"{d.get('sku') or ''} · per {d.get('unit') or 'piece'}".strip(" ·"))[:300] or None
    item.income_account_id = item.income_account_id or _account(db, b.id, "sales", "Sales", "income", "income").id
    rate = int(d.get("vat") or 0) * 100
    tax = db.scalar(select(TaxRate).where(TaxRate.org_id == b.id, TaxRate.rate == rate, TaxRate.is_active.is_(True))
                    .order_by(TaxRate.name).limit(1))
    item.tax_rate_id = tax.id if tax is not None else None
    item.is_active = bool(d.get("active", True))


# ---------- shared data: spending budgets ----------
# Service Desk's sources of funds (bank accounts, petty cash) and their yearly budgets: what was paid from each and what
# approved requests still commit come from there; a budget changed here goes back to Service Desk.

@handles("desk.fund.changed")
def _desk_fund(event: dict, db: Session) -> None:
    from .models import FundBudget

    b, d = _business(db, event), event["data"]
    if b is None:
        return
    link = f"desk:{d['fund_id']}"
    f = db.scalar(select(FundBudget).where(FundBudget.org_id == b.id, FundBudget.linked == link))
    if d.get("removed"):
        if f is not None:
            db.delete(f)
        return
    if f is None:
        f = FundBudget(org_id=b.id, linked=link, name=d["name"][:120], spent=0, committed=0, is_active=True)
        db.add(f)
    f.name, f.currency = d["name"][:120], (d.get("currency") or b.currency)[:3]
    f.year, f.budget = d.get("year"), d.get("budget")
    f.spent, f.committed, f.is_active = int(d.get("spent") or 0), int(d.get("committed") or 0), bool(d.get("active", True))
    if f.account_id is None:  # the bookkeeper's choice is kept; until then, the best guess
        guess = _guess_money(db, b.id, f.name, d.get("number"))
        f.account_id = guess.id if guess is not None else None


def _guess_money(db: Session, org_id, name: str | None, number: str | None = None):
    """The bank or cash account of the books that is this source of funds: the same name, else the same bank account
    number. None when nothing matches (the bookkeeper chooses)."""
    from sqlalchemy import func

    from .models import Account

    money = select(Account).where(Account.org_id == org_id, Account.detail.in_(("bank", "cash")), Account.is_active.is_(True))
    if name:
        a = db.scalar(money.where(func.lower(Account.name) == name.strip().lower()))
        if a is not None:
            return a
    digits = "".join(ch for ch in (number or "") if ch.isdigit())
    if digits:
        for a in db.scalars(money.where(Account.bank_number.is_not(None))):
            if "".join(ch for ch in a.bank_number if ch.isdigit()) == digits:
                return a
    return None


def _fund_money(db: Session, org_id, link: str | None, name: str | None, method: str | None):
    """The account a Service Desk payment is paid from: the one chosen for its source of funds, else the one of the same
    name or number, else the usual account for how it was paid (no new account is made for it)."""
    from .models import Account, FundBudget

    if link:
        f = db.scalar(select(FundBudget).where(FundBudget.org_id == org_id, FundBudget.linked == link))
        if f is not None and f.account_id:
            a = db.get(Account, f.account_id)
            if a is not None and a.is_active:
                return a
    return _guess_money(db, org_id, name) or _money(db, org_id, method)


# ---------- company groups ----------

@handles("identity.group.changed")
def _group(event: dict, db: Session) -> None:
    """The companies this one's group reports consolidate (set by their owner in the Nezal account)."""
    from .models import GroupMember

    b = _business(db, event)
    if b is None:
        return
    for m in db.scalars(select(GroupMember).where(GroupMember.org_id == b.id)).all():
        db.delete(m)
    db.flush()
    for m in event["data"].get("members") or []:
        db.add(GroupMember(org_id=b.id, member_id=uuid.UUID(m["org_id"]), slug=str(m["slug"])[:32], name=str(m["name"])[:160]))
