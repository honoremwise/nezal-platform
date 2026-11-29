"""Without signing in, on servicedesk.<business>.<domain>:

- the help centre: published articles for customers, and the contact form of the customer desks;
- a ticket's secret link (/t/<token>), sent by email: the requester reads it, answers and rates it;
- inbound email: the company's mail provider posts each email sent to a desk's address to
  /api/inbound/email/<desk inbound token>; a reply to a ticket (its number "[#123]" in the subject, from the
  requester or an agent) is added to it, anything else becomes a new ticket.
"""

import re
import uuid
from collections.abc import Iterator
from datetime import timedelta

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from .. import auth, richtext, service
from .articles import _summary
from ..db import owner_engine, session_for
from ..models import Agent, Article, Business, Desk, Ticket, utcnow
from ..service import EMAIL, clean, problem
from .tickets import RatingIn, clock, rate

router = APIRouter(prefix="/api")
PER_HOUR = 5  # new tickets from one email address through the form, per hour
NUMBER = re.compile(r"\[#(\d{1,9})\]")


def business_of(request: Request) -> uuid.UUID:
    """The business this address belongs to (the owner reads it: there is no signed-in person here)."""
    slug = auth.business_slug(request)
    if slug is None:
        raise problem(404, "not_found")
    with owner_engine().connect() as conn:
        org_id = conn.execute(text("SELECT id FROM businesses WHERE slug = :s"), {"s": slug}).scalar()
    if org_id is None:
        raise problem(404, "not_found")
    return org_id


def public_db(request: Request) -> Iterator[Session]:
    yield from session_for(business_of(request))


def _business(db: Session) -> Business:
    b = db.scalar(select(Business))
    if b is None:
        raise problem(404, "not_found")
    return b


def _portal(db: Session) -> Business:
    b = _business(db)
    if not b.portal_enabled:
        raise problem(404, "portal_closed")
    return b


# ---------- the help centre ----------

def article_out(a: Article, full: bool = False) -> dict:
    out = {"id": str(a.id), "title": a.title, "updated_at": a.updated_at.isoformat(),
           "summary": _summary(a.body)}
    if full:
        out["body"] = richtext.show(a.body)
    return out


@router.get("/public/help")
def help_centre(q: str = "", db: Session = Depends(public_db)):
    b = _portal(db)
    desks = db.scalars(select(Desk).where(Desk.kind == "customers", Desk.is_active.is_(True)).order_by(Desk.name)).all()
    query = select(Article).where(Article.status == "published", Article.audience.in_(("customers", "all")))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Article.title.ilike(like), Article.body.ilike(like)))
    articles = db.scalars(query.order_by(Article.views.desc(), Article.title).limit(50)).all()
    return {"business": b.name, "desks": [{"id": str(d.id), "name": d.name, "description": d.description,
                                           "categories": [{"id": str(c.id), "name": c.name} for c in d.categories if c.is_active]}
                                          for d in desks],
            "articles": [article_out(a) for a in articles]}


@router.get("/public/articles/{article_id}")
def public_article(article_id: uuid.UUID, db: Session = Depends(public_db)):
    _portal(db)
    a = db.scalar(select(Article).where(Article.id == article_id, Article.status == "published",
                                        Article.audience.in_(("customers", "all"))))
    if a is None:
        raise problem(404, "not_found")
    a.views += 1
    db.commit()
    return article_out(a, full=True)


class VoteIn(BaseModel):
    helpful: bool


@router.post("/public/articles/{article_id}/vote")
def vote(article_id: uuid.UUID, data: VoteIn, db: Session = Depends(public_db)):
    a = db.scalar(select(Article).where(Article.id == article_id, Article.status == "published"))
    if a is None:
        raise problem(404, "not_found")
    if data.helpful:
        a.helpful += 1
    else:
        a.not_helpful += 1
    db.commit()
    return {"ok": True}


class ContactIn(BaseModel):
    desk_id: uuid.UUID
    category_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=100_000)
    website: str = ""  # left empty by people; filled in by robots that fill every field
    attachments: list[dict] = Field(default_factory=list, max_length=10)  # uploaded first: [{"id", "claim"}]
    format: Literal["text", "html"] = "text"


@router.post("/public/tickets", status_code=201)
def contact(data: ContactIn, db: Session = Depends(public_db)):
    """The contact form: a ticket on a customer desk; the link to follow it goes to the email given."""
    b = _portal(db)
    if data.website:
        return {"ok": True}  # a robot: pretend it worked
    email = data.email.strip().lower()
    if not EMAIL.match(email):
        raise problem(422, "invalid", "email")
    desk = db.scalar(select(Desk).where(Desk.id == data.desk_id, Desk.kind == "customers", Desk.is_active.is_(True)))
    if desk is None:
        raise problem(422, "invalid", "desk_id")
    recent = db.scalar(select(func.count()).select_from(Ticket).where(
        Ticket.requester_email == email, Ticket.source == "web", Ticket.created_at > utcnow() - timedelta(hours=1)))
    if recent >= PER_HOUR:
        raise problem(429, "too_many_requests")
    category = data.category_id if data.category_id and any(c.id == data.category_id for c in desk.categories) else None
    html = data.format == "html"
    body = richtext.clean(data.body) if html else clean(data.body)
    if not clean(data.subject) or not body or (html and richtext.is_empty(body)) or not clean(data.name):
        raise problem(422, "invalid", "body")
    from ..files import claimable
    uploads = claimable(db, data.attachments, "public") if data.attachments else {}
    t = service.new_ticket(db, desk, subject=clean(data.subject), body=body, requester_email=email,
                           requester_name=clean(data.name), requester_user_id=None, source="web", category_id=category,
                           files=uploads, body_format=data.format)
    db.commit()
    return {"ok": True, "number": t.number, "business": b.name}


# ---------- a ticket's secret link ----------

def _by_token(db: Session, token: str) -> Ticket:
    t = db.scalar(select(Ticket).where(Ticket.token == token)) if 20 <= len(token) <= 43 else None
    if t is None:
        raise problem(404, "not_found")
    return t


def token_out(t: Ticket) -> dict:
    from sqlalchemy.orm import object_session

    from ..files import of_ticket
    from .tickets import with_files
    return {"number": t.number, "subject": t.subject, "status": t.status, "desk": t.desk.name,
            "requester_name": t.requester_name, "created_at": t.created_at.isoformat(), "rating": t.rating,
            "answers": t.answers or [], "clock": clock(t),
            "messages": with_files([{"id": str(m.id), "kind": m.kind, "author_kind": m.author_kind, "author_name": m.author_name,
                                     "body": m.body, "format": m.format, "created_at": m.created_at.isoformat()}
                                    for m in t.messages if m.kind != "note"], of_ticket(object_session(t), t.id))}


@router.get("/public/t/{token}")
def by_token(token: str, db: Session = Depends(public_db)):
    return {"business": _business(db).name, **token_out(_by_token(db, token))}


class AnswerIn(BaseModel):
    body: str = Field(default="", max_length=100_000)
    format: Literal["text", "html"] = "text"
    attachments: list[dict] = Field(default_factory=list, max_length=10)


@router.post("/public/t/{token}/messages", status_code=201)
def answer_by_token(token: str, data: AnswerIn, db: Session = Depends(public_db)):
    t = _by_token(db, token)
    from ..files import claimable
    uploads = claimable(db, data.attachments, "public") if data.attachments else {}
    empty = richtext.is_empty(data.body) if data.format == "html" else not clean(data.body)
    if empty and not uploads:
        raise problem(422, "body_required", "body")
    service.reply(db, t, author_kind="requester", name=t.requester_name, email=t.requester_email, body=data.body,
                  files=uploads, fmt=data.format)
    db.commit()
    return token_out(t)


@router.post("/public/t/{token}/rate")
def rate_by_token(token: str, data: RatingIn, db: Session = Depends(public_db)):
    t = _by_token(db, token)
    rate(db, t, data)
    db.commit()
    return token_out(t)


# ---------- inbound email ----------

class InboundIn(BaseModel):
    """What the mail provider sends for each email (most can be set up to post these fields)."""
    sender: str = Field(alias="from", min_length=3, max_length=320)
    name: str | None = Field(default=None, max_length=120)
    subject: str = Field(default="", max_length=500)
    text: str = Field(default="", max_length=50_000)

    model_config = {"populate_by_name": True}


def _address(sender: str) -> tuple[str, str | None]:
    """'Aline Uwase <aline@x.rw>' -> ('aline@x.rw', 'Aline Uwase')"""
    m = re.match(r"^\s*\"?([^\"<]*?)\"?\s*<([^>]+)>\s*$", sender)
    if m:
        return m.group(2).strip().lower(), (m.group(1).strip() or None)
    return sender.strip().lower(), None


def _without_quote(body: str) -> str:
    """The new text of a reply, without the quoted earlier message below it."""
    lines = []
    for line in body.splitlines():
        if line.startswith(">") or re.match(r"^On .+wrote:\s*$", line) or line.strip() == "-- ":
            break
        lines.append(line)
    return "\n".join(lines).strip() or body.strip()


@router.post("/inbound/email/{inbound_token}", status_code=201)
def inbound(inbound_token: str, data: InboundIn, db: Session = Depends(public_db)):
    desk = db.scalar(select(Desk).where(Desk.inbound_token == inbound_token)) if len(inbound_token) >= 20 else None
    if desk is None:
        raise problem(404, "not_found")
    email, name = _address(data.sender)
    if not EMAIL.match(email):
        raise problem(422, "invalid", "from")
    body = _without_quote(data.text or "")
    found = NUMBER.search(data.subject or "")
    if found:
        t = db.scalar(select(Ticket).where(Ticket.number == int(found.group(1))))
        if t is not None:
            agent = db.scalar(select(Agent).where(Agent.desk_id == t.desk_id, Agent.email == email))
            if t.requester_email == email or agent is not None:
                if t.status != "declined":
                    service.reply(db, t, author_kind="agent" if agent and t.requester_email != email else "requester",
                                  name=(agent.name if agent else name) or t.requester_name, email=email,
                                  body=body or "(empty email)", via="email")
                    db.commit()
                    return {"ticket": t.number, "added": True}
    if not desk.is_active:
        raise problem(422, "desk_closed")
    subject = NUMBER.sub("", re.sub(r"^\s*((re|fw|fwd)\s*:\s*)+", "", data.subject or "", flags=re.I)).strip() or "(no subject)"
    t = service.new_ticket(db, desk, subject=subject[:200], body=body or "(empty email)", requester_email=email,
                           requester_name=name or email, requester_user_id=None, source="email", via="email")
    db.commit()
    return {"ticket": t.number, "added": False}
