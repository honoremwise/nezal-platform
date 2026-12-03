"""Tickets. Agents work the tickets of their desks (administrators: every desk); requesters see their own;
approvers see the requests waiting for them."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import OPEN_STATUSES, Agent, Category, Desk, Message, RequestType, Ticket, utcnow
from .. import files as filestore
from .. import richtext
from .. import service
from ..service import EMAIL, clean
from .api import my_desks, problem, tenant_db, who

router = APIRouter(prefix="/api")


def clock(t: Ticket, now: datetime | None = None) -> dict:
    """Where the ticket stands against its deadlines: minutes left (negative: late), or met / missed."""
    now = now or utcnow()
    stopped = t.paused_at is not None
    def left(deadline: datetime) -> int:  # while stopped, the time left stays as it was when it stopped
        return int((deadline - (t.paused_at if stopped else now)).total_seconds() // 60)
    respond = {"due": t.respond_by.isoformat(), "done": t.first_response_at.isoformat() if t.first_response_at else None,
               "breached": t.respond_breached or (t.first_response_at is None and not stopped and now > t.respond_by)}
    resolve = {"due": t.resolve_by.isoformat(), "done": t.resolved_at.isoformat() if t.resolved_at else None,
               "breached": t.resolve_breached or (t.resolved_at is None and not stopped and now > t.resolve_by)}
    if t.first_response_at is None:
        respond["minutes_left"] = left(t.respond_by)
    if t.resolved_at is None:
        resolve["minutes_left"] = left(t.resolve_by)
    return {"respond": respond, "resolve": resolve, "stopped": stopped}


def row(t: Ticket) -> dict:
    return {"id": str(t.id), "number": t.number, "subject": t.subject, "status": t.status, "priority": t.priority,
            "desk_id": str(t.desk_id), "desk": t.desk.name, "desk_kind": t.desk.kind,
            "type": t.type.name if t.type else None, "category": t.category.name if t.category else None,
            "requester_name": t.requester_name, "requester_email": t.requester_email,
            "assignee_email": t.assignee_email, "assignee_name": t.assignee_name, "source": t.source,
            "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat(), "clock": clock(t),
            "rating": t.rating}


def with_files(messages: list[dict], found: list[dict]) -> list[dict]:
    by_message: dict[str, list[dict]] = {}
    for f in found:
        if f["message_id"]:
            by_message.setdefault(f["message_id"], []).append({k: f[k] for k in ("id", "name", "size", "type")})
    return [{**m, "files": by_message.get(m.get("id") or "", [])} for m in messages]


def detail(t: Ticket, agent: bool, person: Person) -> dict:
    from sqlalchemy.orm import object_session

    waiting = service.waiting_approver(t)
    messages = [m for m in t.messages if agent or m.kind != "note"]
    found = filestore.of_ticket(object_session(t), t.id)
    return {**row(t), "answers": t.answers or [], "approvals": t.approvals or [], "context": t.context or {},
            "category_id": str(t.category_id) if t.category_id else None, "rating_comment": t.rating_comment,
            "waiting_for": waiting, "can_decide": bool(waiting and waiting["email"] == person.email.lower()
                                                       and person.email.lower() != t.requester_email),
            "is_agent": agent, "is_requester": t.requester_email == person.email.lower(),
            "payment": t.payment or {},
            # Asked to change it: the requester gets the form back, to change and send again.
            "form": (t.type.fields or []) if t.status == "changes" and t.type and t.requester_email == person.email.lower() else None,
            "messages": with_files([{"id": str(m.id), "kind": m.kind, "author_kind": m.author_kind, "author_name": m.author_name,
                                     "body": m.body, "format": m.format, "via": m.via, "created_at": m.created_at.isoformat()}
                                    for m in messages], found)}


def _ticket(db: Session, person: Person, ticket_id: uuid.UUID) -> tuple[Ticket, bool]:
    """The ticket and whether this person works it as an agent; 404 for anyone else."""
    t = db.scalar(select(Ticket).where(Ticket.id == ticket_id, Ticket.org_id == person.org_id))
    if t is None:
        raise problem(404, "not_found")
    agent = t.desk_id in my_desks(db, person)
    me = person.email.lower()
    approver = any(a["email"] == me for a in t.approvals or [])
    if not agent and t.requester_email != me and not approver:
        raise problem(404, "not_found")
    return t, agent


def _agent_ticket(db: Session, person: Person, ticket_id: uuid.UUID) -> Ticket:
    t, agent = _ticket(db, person, ticket_id)
    if not agent:
        raise problem(403, "agents_only")
    return t


# ---------- the queue ----------

@router.get("/tickets")
def queue(desk_id: uuid.UUID | None = None, status: str = "open", assignee: str = "", priority: str = "",
          overdue: bool = False, q: str = "", limit: int = Query(200, ge=1, le=500),
          person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """status: open (every status still to do), a single status, or all. assignee: me, none or an email."""
    desks = my_desks(db, person)
    if not desks:
        raise problem(403, "agents_only")
    query = select(Ticket).where(Ticket.org_id == person.org_id, Ticket.desk_id.in_(list(desks)))
    if desk_id:
        query = query.where(Ticket.desk_id == desk_id)
    if status == "open":
        query = query.where(Ticket.status.in_(OPEN_STATUSES))
    elif status != "all":
        query = query.where(Ticket.status == status)
    if assignee == "me":
        query = query.where(Ticket.assignee_email == person.email.lower())
    elif assignee == "none":
        query = query.where(Ticket.assignee_email.is_(None))
    elif assignee:
        query = query.where(Ticket.assignee_email == assignee.lower())
    if priority:
        query = query.where(Ticket.priority == priority)
    if q.strip():
        text = f"%{q.strip()}%"
        number = int(q.strip().lstrip("#")) if q.strip().lstrip("#").isdigit() else -1
        query = query.where(or_(Ticket.subject.ilike(text), Ticket.requester_name.ilike(text),
                                Ticket.requester_email.ilike(text), Ticket.number == number))
    now = utcnow()
    if overdue:
        query = query.where(Ticket.status.in_(("new", "open")), or_(
            Ticket.resolve_by < now, (Ticket.first_response_at.is_(None)) & (Ticket.respond_by < now)))
    rows = db.scalars(query.order_by(Ticket.resolve_by).limit(limit)).all()
    counts = dict(db.execute(select(Ticket.status, func.count()).where(
        Ticket.org_id == person.org_id, Ticket.desk_id.in_(list(desks))).group_by(Ticket.status)).all())
    mine = db.scalar(select(func.count()).select_from(Ticket).where(
        Ticket.desk_id.in_(list(desks)), Ticket.status.in_(OPEN_STATUSES), Ticket.assignee_email == person.email.lower())) or 0
    late = db.scalar(select(func.count()).select_from(Ticket).where(
        Ticket.desk_id.in_(list(desks)), Ticket.status.in_(("new", "open")),
        or_(Ticket.resolve_by < now, (Ticket.first_response_at.is_(None)) & (Ticket.respond_by < now)))) or 0
    return {"tickets": [row(t) for t in rows], "counts": {**counts, "mine": mine, "overdue": late}}


# ---------- raising a request ----------

class TicketIn(BaseModel):
    id: uuid.UUID | None = None  # asked on a phone offline: sent again, it is recorded once
    desk_id: uuid.UUID
    type_id: uuid.UUID | None = None
    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)
    answers: dict = Field(default_factory=dict)
    priority: Literal["low", "normal", "high", "urgent"] | None = None  # agents only
    category_id: uuid.UUID | None = None
    # An agent raising a ticket for someone else (a phone call, someone at the counter).
    requester_email: str | None = Field(default=None, max_length=254)
    requester_name: str | None = Field(default=None, max_length=120)
    # Raised from another Nezal application: {"app": "hr", "page": "/payroll/runs/..."}
    context: dict = Field(default_factory=dict)
    # Files uploaded first (POST /api/files): [{"id", "claim"}]. Files answering a form field go in answers instead.
    attachments: list[dict] = Field(default_factory=list, max_length=filestore.MAX_PER_SEND)
    # html: the body and the long-text answers come from the rich text editor (cleaned here before they are kept).
    format: Literal["text", "html"] = "text"


@router.post("/tickets", status_code=201)
def raise_ticket(data: TicketIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    if data.id and db.get(Ticket, data.id) is not None:
        t, agent = _ticket(db, person, data.id)
        return detail(t, agent, person)
    desk = db.scalar(select(Desk).where(Desk.id == data.desk_id, Desk.org_id == person.org_id, Desk.is_active.is_(True)))
    if desk is None:
        raise problem(404, "not_found", "desk_id")
    agent = desk.id in my_desks(db, person)
    on_behalf = bool(clean(data.requester_email)) and agent
    if desk.kind == "customers" and not agent:
        raise problem(403, "agents_only")  # customers write through the help centre or by email
    rtype = None
    if data.type_id:
        rtype = db.scalar(select(RequestType).where(RequestType.id == data.type_id, RequestType.desk_id == desk.id,
                                                    RequestType.is_active.is_(True)))
        if rtype is None:
            raise problem(422, "invalid", "type_id")
    me = person.email.lower()
    refs = (filestore.refs_in(data.answers, rtype.fields or []) if rtype else []) + list(data.attachments)
    uploads = filestore.claimable(db, refs, me) if refs else {}
    html = data.format == "html"
    answers = service.check_answers(rtype, data.answers, uploads, html, db) if rtype else []
    body = richtext.clean(data.body or "") if html else clean(data.body)
    if html and richtext.is_empty(body or ""):
        body = None
    subject = clean(data.subject) or (rtype.name if rtype else None)
    if not subject:
        raise problem(422, "subject_required", "subject")
    if not rtype and not body:
        raise problem(422, "body_required", "body")
    category_id = None
    if data.category_id:
        if not db.scalar(select(Category.id).where(Category.id == data.category_id, Category.desk_id == desk.id)):
            raise problem(422, "invalid", "category_id")
        category_id = data.category_id
    if on_behalf:
        email = data.requester_email.strip().lower()
        if not EMAIL.match(email):
            raise problem(422, "invalid", "requester_email")
        requester = (email, clean(data.requester_name) or email, None)
    else:
        requester = (person.email.lower(), who(person), person.user_id)
    context = {k: str(v)[:300] for k, v in (data.context or {}).items() if k in ("app", "page", "record")}
    source = context.get("app") if context.get("app") in ("hr", "pos", "campus", "tasks", "projects", "finance") else ("agent" if on_behalf else "portal")
    t = service.new_ticket(db, desk, subject=subject, body=body, requester_email=requester[0],
                           requester_name=requester[1], requester_user_id=requester[2], source=source,
                           priority=data.priority if agent else None, category_id=category_id, rtype=rtype,
                           answers=answers, context=context, by_agent=who(person) if on_behalf else None,
                           files=uploads, body_format=data.format, id=data.id)
    db.commit()
    service.to_calendar(db, t)
    return detail(t, agent, person)


@router.get("/my/tickets")
def my_tickets(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Ticket).where(Ticket.org_id == person.org_id, Ticket.requester_email == person.email.lower())
                      .order_by(Ticket.created_at.desc()).limit(200)).all()
    return [row(t) for t in rows]


@router.get("/tickets/{ticket_id}")
def get_ticket(ticket_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, agent = _ticket(db, person, ticket_id)
    out = detail(t, agent, person)
    if agent:
        out["agents"] = [{"email": a.email, "name": a.name, "role": a.role} for a in service.agents_of(db, t.desk_id)]
        out["categories"] = [{"id": str(c.id), "name": c.name} for c in t.desk.categories if c.is_active]
    return out


# ---------- the conversation ----------

class MessageIn(BaseModel):
    id: uuid.UUID | None = None  # written on a phone offline: sent again, it is recorded once
    body: str = Field(default="", max_length=100_000)
    format: Literal["text", "html"] = "text"
    internal: bool = False  # an internal note: agents only, the requester never sees it
    attachments: list[dict] = Field(default_factory=list, max_length=filestore.MAX_PER_SEND)  # [{"id", "claim"}]


@router.post("/tickets/{ticket_id}/messages", status_code=201)
def add_message(ticket_id: uuid.UUID, data: MessageIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, agent = _ticket(db, person, ticket_id)
    if data.id and db.get(Message, data.id) is not None:
        return detail(t, agent, person)
    uploads = filestore.claimable(db, data.attachments, person.email.lower()) if data.attachments else {}
    empty = richtext.is_empty(data.body) if data.format == "html" else not clean(data.body)
    if empty and not uploads:
        raise problem(422, "body_required", "body")
    if data.internal and not agent:
        raise problem(403, "agents_only")
    me = person.email.lower()
    if not agent and t.requester_email != me:
        raise problem(403, "not_your_ticket")  # an approver answers through the approval itself
    as_agent = agent and t.requester_email != me
    service.reply(db, t, author_kind="agent" if as_agent else "requester", name=who(person), email=me, body=data.body,
                  internal=data.internal, files=uploads, fmt=data.format, id=data.id)
    db.commit()
    service.to_calendar(db, t)
    return detail(t, agent, person)


class ChangeIn(BaseModel):
    status: str | None = None
    priority: str | None = None
    assignee_email: str | None = None  # "" unassigns
    category_id: uuid.UUID | None = None
    desk_id: uuid.UUID | None = None


@router.patch("/tickets/{ticket_id}")
def change_ticket(ticket_id: uuid.UUID, data: ChangeIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t = _agent_ticket(db, person, ticket_id)
    name = who(person)
    if data.desk_id and data.desk_id != t.desk_id:
        target = db.scalar(select(Desk).where(Desk.id == data.desk_id, Desk.org_id == person.org_id, Desk.is_active.is_(True)))
        if target is None:
            raise problem(422, "invalid", "desk_id")
        service.event(t, f"Moved from {t.desk.name} to {target.name}.", name)
        t.desk, t.desk_id, t.category_id = target, target.id, None
        t.assignee_email = t.assignee_name = None
    if data.priority:
        service.set_priority(t, data.priority, name)
    if data.category_id is not None:
        if not db.scalar(select(Category.id).where(Category.id == data.category_id, Category.desk_id == t.desk_id)):
            raise problem(422, "invalid", "category_id")
        t.category_id = data.category_id
    if data.assignee_email is not None:
        email = data.assignee_email.strip().lower()
        agent = None
        if email:
            agent = db.scalar(select(Agent).where(Agent.desk_id == t.desk_id, Agent.email == email))
            if agent is None:
                raise problem(422, "not_an_agent", "assignee_email")
        service.assign(db, t, agent, name)
    if data.status:
        service.set_status(db, t, data.status, name)
    t.updated_at = utcnow()
    db.commit()
    service.to_calendar(db, t)
    db.refresh(t)
    return get_ticket(t.id, person, db)


@router.post("/tickets/{ticket_id}/take")
def take(ticket_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Assign it to myself (an agent of its desk)."""
    t = _agent_ticket(db, person, ticket_id)
    agent = db.scalar(select(Agent).where(Agent.desk_id == t.desk_id, Agent.email == person.email.lower()))
    if agent is None:
        raise problem(422, "not_an_agent")
    service.assign(db, t, agent, who(person))
    db.commit()
    service.to_calendar(db, t)
    return get_ticket(t.id, person, db)


# ---------- approvals ----------

@router.get("/approvals")
def my_approvals(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Requests waiting for this person's decision, then the ones they decided recently."""
    me = person.email.lower()
    waiting = [t for t in db.scalars(select(Ticket).where(Ticket.org_id == person.org_id, Ticket.status == "approval",
                                                          Ticket.approvals.contains([{"email": me}]))
                                     .order_by(Ticket.created_at))
               if (service.waiting_approver(t) or {}).get("email") == me]
    decided = db.scalars(select(Ticket).where(Ticket.org_id == person.org_id, Ticket.approvals.contains([{"email": me}]))
                         .order_by(Ticket.updated_at.desc()).limit(30)).all()
    return {"waiting": [{**row(t), "answers": t.answers} for t in waiting],
            "decided": [row(t) for t in decided if t not in waiting]}


class DecisionIn(BaseModel):
    approve: bool
    changes: bool = False  # neither: ask the requester to change the request (the note says what)
    note: str | None = Field(default=None, max_length=6_000_000)  # formatted text, pictures inside; at most 500 characters of words


@router.post("/tickets/{ticket_id}/decide")
def decide(ticket_id: uuid.UUID, data: DecisionIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, agent = _ticket(db, person, ticket_id)
    service.decide(db, t, person.email, who(person), data.approve and not data.changes, data.note, data.changes)
    t.updated_at = utcnow()
    db.commit()
    service.to_calendar(db, t)
    return detail(t, agent, person)


class AmendIn(BaseModel):
    answers: dict = Field(default_factory=dict)
    format: Literal["text", "html"] = "html"


@router.put("/tickets/{ticket_id}/answers")
def amend(ticket_id: uuid.UUID, data: AmendIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The requester sends the form again, changed as an approver asked. Files already on the request are kept by their
    id alone; new ones come with their claim."""
    t, agent = _ticket(db, person, ticket_id)
    me = person.email.lower()
    if t.requester_email != me:
        raise problem(403, "not_your_ticket")
    if t.status != "changes" or t.type is None:
        raise problem(409, "no_changes_asked")
    from ..models import Attachment

    have = {str(a.id): a for a in db.scalars(select(Attachment).where(Attachment.ticket_id == t.id))}
    refs = filestore.refs_in(data.answers, t.type.fields or [])
    new = filestore.claimable(db, [r for r in refs if str(r.get("id")) not in have], me)
    kept = {k: a for k, a in have.items() if any(str(r.get("id")) == k for r in refs)}
    answers = service.check_answers(t.type, data.answers, {**kept, **new}, data.format == "html", db)
    service.amend(db, t, answers, who(person))
    if new:
        db.flush()
        filestore.join(new, t.id, t.messages[-1].id, {x["id"]: a["key"] for a in answers if a["kind"] == "file" for x in a["value"]})
    db.commit()
    return detail(t, agent, person)


# ---------- satisfaction ----------

class RatingIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=500)


def rate(db: Session, t: Ticket, data: RatingIn) -> None:
    if t.status not in ("resolved", "closed"):
        raise problem(409, "not_resolved")
    t.rating, t.rating_comment = data.rating, clean(data.comment)
    service.event(t, f"Rated {data.rating}/5." + (f" “{t.rating_comment}”" if t.rating_comment else ""), t.requester_name)


@router.post("/tickets/{ticket_id}/rate")
def rate_ticket(ticket_id: uuid.UUID, data: RatingIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, agent = _ticket(db, person, ticket_id)
    if t.requester_email != person.email.lower():
        raise problem(403, "not_your_ticket")
    rate(db, t, data)
    db.commit()
    return detail(t, agent, person)
