"""The rules of a ticket: its number, its deadlines, the form of its request type, approvals, replies and status.

Deadlines (response targets): each desk sets, per priority, the minutes to the first answer and to resolution.
The clock starts when the ticket is created, stops while the ticket waits for approval or for the requester
("waiting"), and starts again when it moves on: the deadlines move by the time it was stopped.
"""

import re
import secrets
import uuid
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import notify, richtext
from .models import (DEFAULT_TARGETS, FIELD_KINDS, PRIORITIES, Agent, AuditEntry, Business, Desk, FundingAccount, Message,
                     RequestType, Supplier, Ticket, utcnow)

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE = re.compile(r"^\+?[0-9 ]{7,20}$")
KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_FIELDS = 30


def problem(status: int, code: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {})})


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def audit(db: Session, org_id: uuid.UUID, email: str, name: str, action: str, target: str, **detail) -> None:
    """One line of the audit history (who changed what, when)."""
    db.add(AuditEntry(org_id=org_id, who_email=(email or "").lower()[:254], who_name=(name or email or "Nezal")[:120],
                      action=action[:60], target=target[:200], detail=detail))


# ---------- payment requests ----------

def answer(t: Ticket, kind: str) -> dict | None:
    return next((a for a in t.answers or [] if a["kind"] == kind), None)


def total_of(t: Ticket) -> int | None:
    """A payment request's total (its lines of amounts), if it has one."""
    a = answer(t, "items")
    return a["value"]["total"] if a else None


def is_paid(t: Ticket) -> bool:
    return bool((t.payment or {}).get("paid"))


DUPLICATE_DAYS = 60


def look_for_duplicates(db: Session, t: Ticket) -> list[int]:
    """Other payment requests of the last two months to the same supplier for the same total: perhaps the same invoice
    sent twice. Noted on the request for the approvers and finance to check; never blocks it."""
    total, payee = total_of(t), answer(t, "supplier")
    if total is None or payee is None:
        return []
    since = utcnow() - timedelta(days=DUPLICATE_DAYS)
    found = []
    for other in db.scalars(select(Ticket).where(Ticket.org_id == t.org_id, Ticket.id != t.id, Ticket.created_at >= since,
                                                 Ticket.status != "declined", Ticket.answers.contains([{"kind": "items"}]))
                            .order_by(Ticket.number).limit(1000)):
        p = answer(other, "supplier")
        same_payee = p is not None and ((p.get("ref") and p.get("ref") == payee.get("ref"))
                                        or str(p["value"]).strip().lower() == str(payee["value"]).strip().lower())
        if same_payee and total_of(other) == total:
            found.append(other.number)
    payment = dict(t.payment or {})
    if found:
        payment["duplicates"] = found
        event(t, "Looks like the same payment as " + ", ".join(f"#{n}" for n in found) + ": same supplier, same total.")
    else:
        payment.pop("duplicates", None)
    t.payment = payment
    return found


# ---------- deadlines ----------

def targets_of(desk: Desk) -> dict:
    """Minutes to respond and to resolve, per priority (the desk's own, else the defaults)."""
    own = desk.targets or {}
    return {p: {k: int((own.get(p) or {}).get(k) or DEFAULT_TARGETS[p][k]) for k in ("respond", "resolve")} for p in PRIORITIES}


def set_deadlines(ticket: Ticket, start: datetime) -> None:
    t = targets_of(ticket.desk)[ticket.priority]
    if ticket.first_response_at is None:
        ticket.respond_by = start + timedelta(minutes=t["respond"])
    ticket.resolve_by = start + timedelta(minutes=t["resolve"])


def pause(ticket: Ticket) -> None:
    if ticket.paused_at is None:
        ticket.paused_at = utcnow()


def resume(ticket: Ticket) -> None:
    """The clock goes on: the deadlines move by the time it was stopped."""
    if ticket.paused_at is None:
        return
    stopped = utcnow() - ticket.paused_at
    if ticket.first_response_at is None:
        ticket.respond_by += stopped
    ticket.resolve_by += stopped
    ticket.paused_at = None


# ---------- request types and their forms ----------

def check_fields(fields: list[dict]) -> list[dict]:
    """A form as the company designed it: each field's key, label, kind, required, help and options."""
    if len(fields) > MAX_FIELDS:
        raise problem(422, "too_many_fields", "fields")
    out, keys = [], set()
    for i, f in enumerate(fields):
        label = clean(str(f.get("label") or ""))
        kind = f.get("kind")
        key = clean(str(f.get("key") or "")) or re.sub(r"[^a-z0-9]+", "_", (label or "").lower()).strip("_")[:40]
        if not key or not key[0].isalpha():
            key = f"field_{i + 1}"
        if not label or len(label) > 80:
            raise problem(422, "invalid", f"fields.{i}.label")
        if kind not in FIELD_KINDS:
            raise problem(422, "invalid", f"fields.{i}.kind")
        if not KEY.match(key) or key in keys:
            raise problem(422, "duplicate_field", f"fields.{i}.key")
        keys.add(key)
        field = {"key": key, "label": label, "kind": kind, "required": bool(f.get("required")),
                 "help": (clean(str(f.get("help") or "")) or "")[:200] or None}
        if kind == "select":
            options = [o for o in (clean(str(x)) for x in f.get("options") or []) if o]
            if not options or len(options) > 40 or len(set(options)) != len(options):
                raise problem(422, "invalid", f"fields.{i}.options")
            field["options"] = [o[:80] for o in options]
        if kind in ("money", "items"):
            field["currency"] = (clean(str(f.get("currency") or "")) or "RWF")[:3].upper()
        if kind == "number" and f.get("days_of"):
            field["days_of"] = str(f["days_of"])  # filled with the number of days of that date range
        if kind == "money" and f.get("total_of"):
            refs = [str(x) for x in (f.get("total_of") or [])][:2]
            if len(refs) != 2:
                raise problem(422, "invalid", f"fields.{i}.total_of")
            field["total_of"], field["required"] = refs, False  # worked out: never typed
        out.append(field)
    kinds = {x["key"]: x["kind"] for x in out}
    for i, x in enumerate(out):
        if "days_of" in x and kinds.get(x["days_of"]) != "daterange":
            raise problem(422, "invalid", f"fields.{i}.days_of")
        if "total_of" in x and any(kinds.get(r) not in ("number", "money") or r == x["key"] for r in x["total_of"]):
            raise problem(422, "invalid", f"fields.{i}.total_of")
    return out


MAX_APPROVERS = 10
CONDITIONS = ("gt", "gte", "lt", "lte", "eq", "ne")


def check_approvers(approvers: list[dict], fields: list[dict] | None = None) -> list[dict]:
    """The request type's approval workflow: up to 10 steps, in order. Each step is a person (email) with a name or
    role, and may apply only when an answer of the form meets a condition (an amount above a limit, a choice...)."""
    keys = {f["key"] for f in fields or []}
    out, seen = [], set()
    for i, a in enumerate(approvers[:MAX_APPROVERS]):
        email = (clean(str(a.get("email") or "")) or "").lower()
        if not EMAIL.match(email) or email in seen:
            raise problem(422, "invalid", f"approvers.{i}.email")
        seen.add(email)
        step = {"email": email, "name": (clean(str(a.get("name") or "")) or email)[:120]}
        when = a.get("when")
        if when:
            field, op, value = when.get("field"), when.get("op"), clean(str(when.get("value") or ""))
            if field not in keys or op not in CONDITIONS or value is None:
                raise problem(422, "invalid_condition", f"approvers.{i}.when")
            step["when"] = {"field": field, "op": op, "value": value[:100]}
        out.append(step)
    return out


def step_applies(step: dict, answers: list[dict]) -> bool:
    """Whether a conditional step is needed for these answers (a step without a condition always is)."""
    when = step.get("when")
    if not when:
        return True
    answer = next((a["value"] for a in answers if a["key"] == when["field"]), None)
    op, wanted = when["op"], when["value"]
    if isinstance(answer, dict) and "total" in answer:
        answer = answer["total"]  # lines of amounts: their total
    if answer is None or isinstance(answer, (list, dict)):
        return op == "ne"
    try:
        x, y = float(answer), float(wanted)
    except (TypeError, ValueError):
        x, y = str(answer).strip().lower(), wanted.strip().lower()
        if op in ("eq", "ne"):
            return (x == y) == (op == "eq")
        return False
    return {"gt": x > y, "gte": x >= y, "lt": x < y, "lte": x <= y, "eq": x == y, "ne": x != y}[op]


def _value(field: dict, raw, where: str, html: bool = False):
    """The answer to one field, checked; None when left empty. html: long texts come from the rich text editor."""
    kind = field["kind"]
    if kind == "textarea" and html and raw not in (None, ""):
        cleaned = richtext.clean(str(raw))
        if richtext.is_empty(cleaned):
            return None
        if len(richtext.plain(cleaned)) > 4000:
            raise problem(422, "invalid_answer", where)
        return cleaned
    if raw is None or raw == "" or raw == [] or (kind == "daterange" and isinstance(raw, dict) and not any(raw.values())):
        return None
    try:
        if kind in ("text", "textarea"):
            text = str(raw).strip()
            if len(text) > (300 if kind == "text" else 4000):
                raise ValueError
            return text or None
        if kind == "number":
            n = float(raw)
            if n != n or abs(n) > 1e12:
                raise ValueError
            return int(n) if n == int(n) else n
        if kind == "money":
            n = int(round(float(raw)))
            if n < 0 or n > 10**13:
                raise ValueError
            return n
        if kind == "date":
            return date.fromisoformat(str(raw)).isoformat()
        if kind == "daterange":
            start, end = date.fromisoformat(str(raw["from"])), date.fromisoformat(str(raw["to"]))
            if end < start:
                raise ValueError
            return {"from": start.isoformat(), "to": end.isoformat()}
        if kind == "select":
            if str(raw) not in field.get("options", []):
                raise ValueError
            return str(raw)
        if kind == "checkbox":
            if not isinstance(raw, bool):
                raise ValueError
            return raw
        if kind == "email":
            text = str(raw).strip().lower()
            if not EMAIL.match(text):
                raise ValueError
            return text
        if kind == "phone":
            text = str(raw).strip()
            if not PHONE.match(text):
                raise ValueError
            return text
        if kind == "items":
            return _items(raw)
    except (ValueError, TypeError, KeyError):
        raise problem(422, "invalid_answer", where) from None
    raise problem(422, "invalid_answer", where)


MAX_LINES = 50


def _items(raw) -> dict | None:
    """Lines of a description and an amount; empty lines are left out. The total is worked out here, never trusted."""
    if not isinstance(raw, list) or len(raw) > MAX_LINES:
        raise ValueError
    lines = []
    for line in raw:
        text = str((line or {}).get("description") or "").strip()
        amount = (line or {}).get("amount")
        if not text and amount in (None, ""):
            continue
        n = int(round(float(amount)))
        if not text or len(text) > 200 or n <= 0 or n > 10**13:
            raise ValueError
        lines.append({"description": text, "amount": n})
    return {"lines": lines, "total": sum(x["amount"] for x in lines)} if lines else None


def payee_detail(s: Supplier) -> str:
    """Where a supplier or beneficiary is paid, in one line: the bank account, then the MoMo number."""
    bank = " ".join(x for x in (s.bank_name, s.account_number) if x)
    return " · ".join(x for x in (bank, f"MoMo {s.momo_number}" if s.momo_number else "") if x)


def _pick(db: Session | None, rtype: RequestType, field: dict, raw, where: str) -> dict | None:
    """The answer to an account or supplier field: one of the company's own (by id), or a name typed (suppliers only)."""
    if raw in (None, ""):
        return None
    ref = raw.get("id") if isinstance(raw, dict) else raw
    typed = raw.get("name") if isinstance(raw, dict) else None
    model = FundingAccount if field["kind"] == "account" else Supplier
    if ref:
        try:
            found = db.scalar(select(model).where(model.id == uuid.UUID(str(ref)), model.org_id == rtype.org_id,
                                                  model.is_active.is_(True))) if db is not None else None
        except ValueError:
            found = None
        if found is None:
            raise problem(422, "invalid_answer", where)
        if isinstance(found, FundingAccount):
            return {"value": found.name, "ref": str(found.id), "detail": found.number or None}
        return {"value": found.name, "ref": str(found.id), "detail": payee_detail(found) or None, "payee_kind": found.kind}
    name = clean(str(typed or ""))
    if field["kind"] != "supplier" or not name or len(name) > 160:
        raise problem(422, "invalid_answer", where)
    return {"value": name, "ref": None, "detail": None}


def check_answers(rtype: RequestType, raw: dict, files: dict | None = None, html: bool = False,
                  db: Session | None = None) -> list[dict]:
    """The form filled in, checked against the request type's fields (required ones must be answered).
    A file field's answer is a list of uploads ({id, claim}); files holds those already checked (see files.claimable).
    Account and supplier fields are answered with the id of one of the company's own (db finds it)."""
    out = []
    given: dict = {}
    for f in rtype.fields or []:
        where = f"answers.{f['key']}"
        if f.get("total_of"):
            out.append({"key": f["key"], "label": f["label"], "kind": "money", "value": None,
                        "currency": f.get("currency", "RWF"), "_total": f["total_of"]})
            continue
        if f["kind"] == "file":
            given = raw.get(f["key"]) or []
            given = given if isinstance(given, list) else [given]
            try:
                value = [files[str(g["id"])] for g in given] if given else None
            except (KeyError, TypeError):
                raise problem(422, "invalid_answer", where) from None
            if f.get("required") and not value:
                raise problem(422, "answer_required", where)
            if value:
                out.append({"key": f["key"], "label": f["label"], "kind": "file",
                            "value": [{"id": str(a.id), "name": a.filename, "size": a.size} for a in value]})
            continue
        if f["kind"] in ("account", "supplier"):
            picked = _pick(db, rtype, f, raw.get(f["key"]), where)
            if picked is None and f.get("required"):
                raise problem(422, "answer_required", where)
            if picked is not None:
                out.append({"key": f["key"], "label": f["label"], "kind": f["kind"], **picked})
                given[f["key"]] = picked["value"]
            continue
        value = _value(f, raw.get(f["key"]), where, html)
        if f.get("days_of") and isinstance(given.get(f["days_of"]), dict):
            r = given[f["days_of"]]
            days = (date.fromisoformat(r["to"]) - date.fromisoformat(r["from"])).days + 1
            if value is None:
                value = days  # worked out from the dates (first and last day both count)
            elif value > days:
                raise problem(422, "more_days_than_dates", where)
        given[f["key"]] = value
        if f.get("required") and (value is None or (f["kind"] == "checkbox" and value is not True)):
            raise problem(422, "answer_required", where)
        if value is not None:
            out.append({"key": f["key"], "label": f["label"], "kind": f["kind"], "value": value,
                        **({"currency": f.get("currency", "RWF")} if f["kind"] in ("money", "items") else {}),
                        **({"format": "html"} if f["kind"] == "textarea" and html else {})})
    # Totals: the product of their two fields (e.g. days x daily allowance), worked out here, never trusted.
    for a in out:
        refs = a.pop("_total", None)
        if refs is not None:
            x, y = (given.get(r) for r in refs)
            a["value"] = round(x * y) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else None
    return [a for a in out if a["value"] is not None]


def show_answer(a: dict) -> str:
    v = a["value"]
    if a["kind"] == "money":
        return f"{v:,} {a.get('currency', 'RWF')}"
    if a["kind"] == "daterange":
        return f"{v['from']} to {v['to']}"
    if a["kind"] == "checkbox":
        return "Yes" if v else "No"
    if a["kind"] == "file":
        return ", ".join(x["name"] for x in v)
    if a["kind"] == "items":
        cur = a.get("currency", "RWF")
        return "".join(f"\n  - {x['description']}: {x['amount']:,} {cur}" for x in v["lines"]) + f"\n  Total: {v['total']:,} {cur}"
    if a["kind"] in ("account", "supplier"):
        return f"{v} ({a['detail']})" if a.get("detail") else str(v)
    if a.get("format") == "html":
        return richtext.plain(v)
    return str(v)


def answers_text(answers: list[dict]) -> str:
    return "\n".join(f"{a['label']}: {show_answer(a)}" for a in answers)


# ---------- people ----------

def agents_of(db: Session, desk_id: uuid.UUID, leads_only: bool = False) -> list[Agent]:
    q = select(Agent).where(Agent.desk_id == desk_id)
    if leads_only:
        q = q.where(Agent.role == "lead")
    return list(db.scalars(q.order_by(Agent.name)))


def leads_or_agents(db: Session, desk_id: uuid.UUID) -> list[Agent]:
    return agents_of(db, desk_id, leads_only=True) or agents_of(db, desk_id)


def requester_link(t: Ticket, slug: str) -> str:
    """Staff follow their request in the portal; customers through the secret link in their email."""
    return notify.link(slug, f"/requests/{t.id}" if t.requester_user_id else f"/t/{t.token}")


def agent_link(t: Ticket, slug: str) -> str:
    return notify.link(slug, f"/tickets/{t.id}")


def ref(t: Ticket) -> str:
    return f"#{t.number}"


def subject_line(t: Ticket, text: str | None = None) -> str:
    return f"[{ref(t)}] {text or t.subject}"


# ---------- creating a ticket ----------

def new_ticket(db: Session, desk: Desk, *, subject: str, body: str | None, requester_email: str, requester_name: str,
               requester_user_id: uuid.UUID | None, source: str, priority: str | None = None,
               category_id: uuid.UUID | None = None, rtype: RequestType | None = None, answers: list[dict] | None = None,
               context: dict | None = None, by_agent: str | None = None, via: str = "web",
               files: dict | None = None, body_format: str = "text", id: uuid.UUID | None = None) -> Ticket:
    business = db.scalar(select(Business).where(Business.id == desk.org_id).with_for_update())
    business.ticket_seq += 1
    now = utcnow()
    t = Ticket(id=id or uuid.uuid4(), org_id=desk.org_id, desk=desk, desk_id=desk.id, number=business.ticket_seq, subject=subject[:200],
               priority=priority or (rtype.priority if rtype else "normal"), source=source,
               category_id=category_id or (rtype.category_id if rtype else None), type_id=rtype.id if rtype else None,
               answers=answers or [], context=context or {}, requester_email=requester_email.lower()[:254],
               requester_name=requester_name[:120], requester_user_id=requester_user_id,
               token=secrets.token_urlsafe(32), created_at=now, updated_at=now)
    set_deadlines(t, now)
    # Nobody approves their own request: their step is skipped and the next approver decides. If nobody else
    # is left, the desk gets it (and sees that it had no approval).
    # Steps with a condition (an amount above a limit...) are kept only when the answers meet it.
    others = approval_steps(rtype, requester_email, answers or [])
    if others:
        t.status = "approval"
        t.approvals = others
        t.paused_at = now  # the clock starts once it is approved
    else:
        t.status = "new"
    db.add(t)
    html = body_format == "html"
    inline = richtext.picture_ids(body or "") if html else set()
    loose = [f.filename for f in (files or {}).values()
             if str(f.id) not in {x["id"] for a in t.answers if a["kind"] == "file" for x in a["value"]} and str(f.id) not in inline]
    if html:
        text = richtext.from_text(answers_text(t.answers)) + (body or "")
        if loose:
            text += richtext.from_text("Files: " + ", ".join(loose))
    else:
        text = "\n\n".join(x for x in (answers_text(t.answers), body or "") if x)
        if loose:
            text = (text + "\n\nFiles: " + ", ".join(loose)).strip()
    t.messages.append(Message(org_id=t.org_id, kind="reply", author_kind="requester", author_name=t.requester_name,
                              author_email=t.requester_email, body=text or subject, format="html" if html and text else "text",
                              via=via, created_at=now))
    if by_agent:
        event(t, f"Raised by {by_agent} for {t.requester_name}.")
    db.flush()
    look_for_duplicates(db, t)
    if files:
        from .files import join
        keys = {x["id"]: a["key"] for a in t.answers if a["kind"] == "file" for x in a["value"]}
        join(files, t.id, t.messages[0].id, keys)
    _tell_new(db, business, t)
    return t


def event(t: Ticket, text: str, who: str = "Nezal") -> None:
    t.messages.append(Message(org_id=t.org_id, kind="event", author_kind="system", author_name=who[:120], body=text))


def _tell_new(db: Session, business: Business, t: Ticket) -> None:
    detail = answers_text(t.answers)
    notify.tell(db, t, t.requester_email, subject_line(t, f"We received your request: {t.subject}"),
                 f"Hello {t.requester_name},\n\nWe received your request {ref(t)} ({t.desk.name}).\n"
                 + (f"\n{detail}\n" if detail else "")
                 + ("\nIt now waits for approval; we will tell you when it is decided.\n" if t.status == "approval" else "")
                 + f"\nFollow it and answer us here: {requester_link(t, business.slug)}", "ticket_received", f"received:{t.id}")
    if t.status == "approval":
        ask_next_approver(db, business, t)
    else:
        tell_desk_new(db, business, t)


def tell_desk_new(db: Session, business: Business, t: Ticket) -> None:
    for a in agents_of(db, t.desk_id):
        notify.tell(db, t, a.email, subject_line(t, f"New request: {t.subject}"),
                     f"{t.requester_name} raised {ref(t)} on {t.desk.name} ({t.priority}).\n"
                     f"First answer due {t.respond_by:%d %b %H:%M} UTC.\n{agent_link(t, business.slug)}",
                     "ticket_new", f"new:{t.id}:{a.email}")


# ---------- approvals ----------

def approval_steps(rtype: RequestType | None, requester_email: str, answers: list[dict], round: int = 0) -> list[dict]:
    """The approvals a request needs: the type's steps, without the requester's own and those whose condition is not met.
    round: how many times the request was changed and sent again (each round asks every approver again)."""
    return [{"email": a["email"], "name": a["name"], "decision": None, "at": None, "note": None, **({"round": round} if round else {})}
            for a in (rtype.approvers if rtype is not None else [])
            if a["email"] != requester_email.lower() and step_applies(a, answers)]


def waiting_approver(t: Ticket) -> dict | None:
    if t.status != "approval":
        return None
    return next((a for a in t.approvals or [] if a["decision"] is None), None)


def ask_next_approver(db: Session, business: Business, t: Ticket) -> None:
    a = waiting_approver(t)
    if a is None:
        return
    notify.tell(db, t, a["email"], subject_line(t, f"Please approve: {t.subject}"),
                 f"{t.requester_name} asks for: {t.subject} ({t.type.name if t.type else t.desk.name}).\n\n"
                 f"{answers_text(t.answers)}\n\nApprove or decline it here: {notify.link(business.slug, f'/approvals/{t.id}')}",
                 "approval_asked", f"approve:{t.id}:{a['email']}" + (f":{a['round']}" if a.get("round") else ""))


def decide(db: Session, t: Ticket, email: str, name: str, approve: bool, note: str | None, changes: bool = False) -> None:
    """An approver's decision: approve (the next approver is asked, or the desk gets it), decline (with why), or ask the
    requester for changes (with what to change): the requester changes the form and it goes through the approvals again."""
    a = waiting_approver(t)
    if a is None:
        raise problem(409, "not_waiting_for_approval")
    if a["email"] != email.lower():
        raise problem(403, "not_your_approval")
    if email.lower() == t.requester_email:
        raise problem(403, "approve_other_person")  # nobody approves their own request
    note_html = richtext.clean(note or "", embedded=True) if richtext.is_html(note) else (clean(note) or "")
    note_words = richtext.words(note_html) or None
    if (changes or not approve) and not note_words:
        raise problem(422, "note_required", "note")
    if note_words and len(note_words) > 500:
        raise problem(422, "too_long", "note")
    note_html = richtext.show(note_html) if note_words else None
    business = db.get(Business, t.org_id)
    now = utcnow()
    approvals = [dict(x) for x in t.approvals]
    for x in approvals:
        if x["email"] == a["email"] and x["decision"] is None:
            x.update(decision="changes" if changes else "approved" if approve else "declined", at=now.isoformat(),
                     note=note_html, name=name or x["name"])
            break
    t.approvals = approvals
    if changes:
        t.status = "changes"  # the clock stays stopped
        event(t, f"Changes asked by {name}: {note_words}", name)
        notify.tell(db, t, t.requester_email, subject_line(t, "Please change your request"),
                     f"Hello {t.requester_name},\n\n{name} asks you to change your request {ref(t)}: {t.subject}.\n"
                     f"What to change: {note_words}\n\nChange it and send it again here: {requester_link(t, business.slug)}",
                     "approval_changes", f"changes:{t.id}:{now.timestamp():.0f}")
        return
    if not approve:
        t.status, t.closed_at, t.paused_at = "declined", now, None
        event(t, f"Declined by {name}: {note_words}", name)
        notify.tell(db, t, t.requester_email, subject_line(t, "Your request was declined"),
                     f"Hello {t.requester_name},\n\n{name} declined your request {ref(t)}: {t.subject}.\n"
                     f"Why: {note_words}\n\n{requester_link(t, business.slug)}", "approval_declined", f"declined:{t.id}")
        return
    event(t, f"Approved by {name}." + (f" {note_words}" if note_words else ""), name)
    if waiting_approver(t) is not None:
        ask_next_approver(db, business, t)
        return
    t.status = "new"  # everyone approved: the desk works on it, and the clock starts now
    t.paused_at = None
    set_deadlines(t, now)
    notify.tell(db, t, t.requester_email, subject_line(t, "Your request was approved"),
                 f"Hello {t.requester_name},\n\nYour request {ref(t)} ({t.subject}) was approved. {t.desk.name} now works on it.\n"
                 f"\n{requester_link(t, business.slug)}", "approval_done", f"approved:{t.id}")
    tell_desk_new(db, business, t)


def amend(db: Session, t: Ticket, answers: list[dict], name: str) -> list[str]:
    """The requester changed the form after an approver asked for changes: it goes through the approvals again, from the
    first step (the steps are worked out again from the new answers). Returns the labels of the answers that changed."""
    if t.status != "changes":
        raise problem(409, "no_changes_asked")
    before = {a["key"]: a for a in t.answers or []}
    after = {a["key"]: a for a in answers}
    def same(x: dict | None, y: dict | None) -> bool:
        return (x or {}).get("value") == (y or {}).get("value") and (x or {}).get("ref") == (y or {}).get("ref")
    changed = [(after.get(k) or before[k])["label"] for k in [*after, *(k for k in before if k not in after)]
               if not same(before.get(k), after.get(k))]
    t.answers = answers
    rounds = 1 + max([a.get("round", 0) for a in t.approvals or []] or [0])
    business = db.get(Business, t.org_id)
    now = utcnow()
    lines = "\n".join(f"{a['label']}: {show_answer(a)}" for a in answers if a["label"] in changed)
    event(t, f"Changed by {name} and sent again for approval." + (f"\n{lines}" if lines else " Nothing was changed."), name)
    t.approvals = approval_steps(t.type, t.requester_email, answers, rounds)
    t.updated_at = now
    look_for_duplicates(db, t)
    if t.approvals:
        t.status = "approval"
        ask_next_approver(db, business, t)
    else:
        t.status, t.paused_at = "new", None
        set_deadlines(t, now)
        tell_desk_new(db, business, t)
    return changed


# ---------- replies and status ----------

AGENT_STATUSES = ("new", "open", "waiting", "resolved", "closed")


def words(m: Message) -> str:
    """A message as plain text, for emails."""
    return richtext.plain(m.body) if m.format == "html" else m.body


def reply(db: Session, t: Ticket, *, author_kind: str, name: str, email: str | None, body: str, internal: bool = False,
          via: str = "web", files: dict | None = None, fmt: str = "text", id: uuid.UUID | None = None) -> Message:
    if t.status in ("declined",):
        raise problem(409, "ticket_declined")
    if t.status in ("approval", "changes") and author_kind == "agent" and not internal:
        raise problem(409, "waiting_for_approval")
    business = db.get(Business, t.org_id)
    now = utcnow()
    html = fmt == "html"
    text = richtext.clean(body) if html else body.strip()
    inline = richtext.picture_ids(text) if html else set()
    names = [f.filename for f in (files or {}).values() if str(f.id) not in inline]
    if names:
        text = text + richtext.from_text("Files: " + ", ".join(names)) if html else (text + "\n\nFiles: " + ", ".join(names)).strip()
    m = Message(id=id or uuid.uuid4(), org_id=t.org_id, kind="note" if internal else "reply", author_kind=author_kind, author_name=name[:120],
                author_email=(email or "").lower() or None, body=text, format="html" if html else "text", via=via, created_at=now)
    t.messages.append(m)
    t.updated_at = now
    if files:
        from .files import join
        db.flush()
        join(files, t.id, m.id)
    if internal:
        return m
    if author_kind == "agent":
        if t.first_response_at is None:
            t.first_response_at = now
            t.respond_breached = t.respond_breached or now > t.respond_by
        if t.status == "new":
            t.status = "open"
        notify.tell(db, t, t.requester_email, subject_line(t), f"{name} wrote:\n\n{words(m)}\n\n"
                     f"Answer here (or reply to this email): {requester_link(t, business.slug)}", "reply_to_requester")
    else:
        if t.status in ("waiting", "resolved", "closed"):
            if t.status in ("resolved", "closed"):
                event(t, "Reopened by the requester's answer.")
                t.resolved_at = t.closed_at = None
            t.status = "open"
            resume(t)
        to = [t.assignee_email] if t.assignee_email else [a.email for a in agents_of(db, t.desk_id)]
        for addr in to:
            notify.tell(db, t, addr, subject_line(t), f"{t.requester_name} answered {ref(t)}:\n\n{words(m)}\n\n"
                         f"{agent_link(t, business.slug)}", "reply_to_agent")
    return m


def set_status(db: Session, t: Ticket, status: str, who: str) -> None:
    if status not in AGENT_STATUSES:
        raise problem(422, "invalid", "status")
    if t.status in ("approval", "changes", "declined"):
        raise problem(409, "ticket_declined" if t.status == "declined" else "waiting_for_approval")
    if status == t.status:
        return
    business = db.get(Business, t.org_id)
    now = utcnow()
    before = t.status
    if status == "waiting":
        pause(t)
    elif before == "waiting":
        resume(t)
    if status == "resolved":
        t.resolved_at = now
        t.resolve_breached = t.resolve_breached or now > t.resolve_by
        notify.tell(db, t, t.requester_email, subject_line(t, f"Resolved: {t.subject}"),
                     f"Hello {t.requester_name},\n\nWe think your request {ref(t)} is solved.\n"
                     f"How did we do? Rate us, or answer if it is not solved: {requester_link(t, business.slug)}",
                     "ticket_resolved", f"resolved:{t.id}:{int(now.timestamp())}")
    elif status == "closed":
        t.closed_at = now
        if t.resolved_at is None:
            t.resolved_at = now
    else:
        t.resolved_at = t.closed_at = None
    t.status = status
    event(t, f"Status: {before} → {status}.", who)


def set_priority(t: Ticket, priority: str, who: str) -> None:
    if priority not in PRIORITIES:
        raise problem(422, "invalid", "priority")
    if priority == t.priority:
        return
    event(t, f"Priority: {t.priority} → {priority}.", who)
    # The deadlines move by the difference between the two priorities' targets (time already stopped is kept).
    targets = targets_of(t.desk)
    old, new = targets[t.priority], targets[priority]
    if t.first_response_at is None:
        t.respond_by += timedelta(minutes=new["respond"] - old["respond"])
    t.resolve_by += timedelta(minutes=new["resolve"] - old["resolve"])
    t.priority = priority


def assign(db: Session, t: Ticket, agent: Agent | None, who: str) -> None:
    if agent is None:
        if t.assignee_email:
            event(t, f"Unassigned from {t.assignee_name}.", who)
        t.assignee_email = t.assignee_name = None
        return
    if t.assignee_email == agent.email:
        return
    t.assignee_email, t.assignee_name = agent.email, agent.name
    event(t, f"Assigned to {agent.name}.", who)
    business = db.get(Business, t.org_id)
    notify.tell(db, t, agent.email, subject_line(t, f"Assigned to you: {t.subject}"),
                 f"{who} gave you {ref(t)} ({t.priority}).\nFirst answer due {t.respond_by:%d %b %H:%M} UTC, "
                 f"resolution by {t.resolve_by:%d %b %H:%M} UTC.\n{agent_link(t, business.slug)}",
                 "ticket_assigned", f"assigned:{t.id}:{agent.email}:{int(utcnow().timestamp())}")


def to_calendar(db: Session, t: Ticket) -> None:
    """An assigned request's deadline on the agent's Nezal calendar (half an hour before it, reminded an hour ahead);
    taken off when the request is solved, paused or unassigned."""
    from . import calendar_link

    key = f"ticket:{t.id}"
    if t.assignee_email and t.status in ("new", "open") and t.resolve_by and t.paused_at is None:
        business = db.get(Business, t.org_id)
        calendar_link.put_item(t.org_id, t.assignee_email, "desk", key, f"Due: {ref(t)} {t.subject}"[:160],
                               starts_at=t.resolve_by - timedelta(minutes=30), ends_at=t.resolve_by,
                               link=agent_link(t, business.slug) if business else None, remind_minutes=60)
    else:
        calendar_link.drop_item(t.org_id, "desk", key)
