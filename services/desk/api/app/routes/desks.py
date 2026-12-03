"""Settings, for service desk administrators: the company's options, desks, categories, agents, response targets
and request types with their forms and approvers. Agents and requesters read the parts they need."""

import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..config import get_settings
from ..models import PRIORITIES, Agent, Business, Category, Desk, RequestType, Ticket
from ..service import EMAIL, audit, check_approvers, check_fields, clean, targets_of
from .api import my_desks, problem, tenant_db, who

router = APIRouter(prefix="/api")


def inbound_url(business: Business, desk: Desk) -> str:
    s = get_settings()
    return f"{s.public_scheme}://{s.application_code}.{business.slug}.{s.base_domain}/api/inbound/email/{desk.inbound_token}"


def type_out(t: RequestType) -> dict:
    return {"id": str(t.id), "desk_id": str(t.desk_id), "name": t.name, "description": t.description,
            "category_id": str(t.category_id) if t.category_id else None, "priority": t.priority,
            "fields": t.fields or [], "approvers": t.approvers or [], "is_active": t.is_active, "position": t.position}


def desk_out(db: Session, d: Desk, full: bool = False) -> dict:
    out = {"id": str(d.id), "name": d.name, "kind": d.kind, "description": d.description, "is_active": d.is_active,
           "categories": [{"id": str(c.id), "name": c.name, "is_active": c.is_active} for c in d.categories]}
    if full:
        business = db.get(Business, d.org_id)
        out.update(targets=targets_of(d), inbound_url=inbound_url(business, d),
                   agents=[{"id": str(a.id), "email": a.email, "name": a.name, "role": a.role} for a in d.agents],
                   types=[type_out(t) for t in db.scalars(select(RequestType).where(RequestType.desk_id == d.id)
                                                           .order_by(RequestType.position, RequestType.name))],
                   open_tickets=db.scalar(select(func.count()).select_from(Ticket).where(
                       Ticket.desk_id == d.id, Ticket.status.in_(("approval", "changes", "new", "open", "waiting")))) or 0)
    return out


def _desk(db: Session, person: Person, desk_id: uuid.UUID) -> Desk:
    d = db.scalar(select(Desk).where(Desk.id == desk_id, Desk.org_id == person.org_id))
    if d is None:
        raise problem(404, "not_found")
    return d


# ---------- the company's options ----------

class OptionsIn(BaseModel):
    support_email: str | None = Field(default=None, max_length=254)
    emails_enabled: bool = True
    portal_enabled: bool = True
    auto_close_days: int = Field(default=3, ge=1, le=60)


def options_out(b: Business) -> dict:
    return {"support_email": b.support_email, "emails_enabled": b.emails_enabled, "portal_enabled": b.portal_enabled,
            "auto_close_days": b.auto_close_days, "help_centre": f"{get_settings().public_scheme}://"
            f"{get_settings().application_code}.{b.slug}.{get_settings().base_domain}/help"}


@router.get("/settings")
def get_options(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return options_out(db.get(Business, person.org_id))


@router.put("/settings")
def save_options(data: OptionsIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    email = (clean(data.support_email) or "").lower() or None
    if email and not EMAIL.match(email):
        raise problem(422, "invalid", "support_email")
    b.support_email, b.emails_enabled, b.portal_enabled, b.auto_close_days = (
        email, data.emails_enabled, data.portal_enabled, data.auto_close_days)
    db.commit()
    return options_out(b)


# ---------- desks ----------

@router.get("/desks")
def list_desks(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Agents and administrators see every desk with its setup; requesters the active staff desks only."""
    mine = my_desks(db, person)
    rows = db.scalars(select(Desk).where(Desk.org_id == person.org_id).order_by(Desk.kind.desc(), Desk.name)).all()
    if person.can_manage:
        return [desk_out(db, d, full=True) for d in rows]
    return [desk_out(db, d, full=d.id in mine) for d in rows if d.id in mine or (d.is_active and d.kind == "staff")]


class Target(BaseModel):
    respond: int = Field(ge=5, le=60 * 24 * 60)
    resolve: int = Field(ge=5, le=60 * 24 * 365)


class DeskIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["staff", "customers"]
    description: str | None = Field(default=None, max_length=300)
    is_active: bool = True
    targets: dict[Literal["low", "normal", "high", "urgent"], Target] | None = None


def _apply_desk(d: Desk, data: DeskIn) -> None:
    name = clean(data.name)
    if not name:
        raise problem(422, "invalid", "name")
    d.name, d.kind, d.description, d.is_active = name, data.kind, clean(data.description), data.is_active
    if data.targets is not None:
        merged = targets_of(d)
        for p, t in data.targets.items():
            if t.resolve < t.respond:
                raise problem(422, "resolve_before_respond", f"targets.{p}")
            merged[p] = {"respond": t.respond, "resolve": t.resolve}
        d.targets = merged


def _unique_name(db: Session, person: Person, name: str, desk_id: uuid.UUID | None = None) -> None:
    q = select(Desk.id).where(Desk.org_id == person.org_id, func.lower(Desk.name) == name.strip().lower())
    if desk_id:
        q = q.where(Desk.id != desk_id)
    if db.scalar(q):
        raise problem(409, "name_taken", "name")


@router.post("/desks", status_code=201)
def create_desk(data: DeskIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _unique_name(db, person, data.name)
    d = Desk(id=uuid.uuid4(), org_id=person.org_id, inbound_token=secrets.token_urlsafe(24), targets={})
    _apply_desk(d, data)
    d.targets = targets_of(d) if data.targets is None else d.targets
    db.add(d)
    db.commit()
    return desk_out(db, d, full=True)


@router.put("/desks/{desk_id}")
def update_desk(desk_id: uuid.UUID, data: DeskIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = _desk(db, person, desk_id)
    _unique_name(db, person, data.name, d.id)
    _apply_desk(d, data)
    db.commit()
    return desk_out(db, d, full=True)


@router.post("/desks/{desk_id}/new-address")
def new_inbound_address(desk_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """A new secret address for inbound email (the old one stops working at once)."""
    d = _desk(db, person, desk_id)
    d.inbound_token = secrets.token_urlsafe(24)
    db.commit()
    return desk_out(db, d, full=True)


# ---------- categories ----------

class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    is_active: bool = True


@router.post("/desks/{desk_id}/categories", status_code=201)
def add_category(desk_id: uuid.UUID, data: CategoryIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = _desk(db, person, desk_id)
    name = clean(data.name)
    if not name or any(c.name.lower() == name.lower() for c in d.categories):
        raise problem(409, "name_taken", "name")
    d.categories.append(Category(org_id=person.org_id, name=name, is_active=data.is_active))
    db.commit()
    return desk_out(db, d, full=True)


@router.put("/categories/{category_id}")
def update_category(category_id: uuid.UUID, data: CategoryIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = db.scalar(select(Category).where(Category.id == category_id, Category.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found")
    name = clean(data.name)
    if not name or db.scalar(select(Category.id).where(Category.desk_id == c.desk_id, Category.id != c.id,
                                                       func.lower(Category.name) == name.lower())):
        raise problem(409, "name_taken", "name")
    c.name, c.is_active = name, data.is_active
    db.commit()
    return desk_out(db, _desk(db, person, c.desk_id), full=True)


# ---------- agents ----------

class AgentIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=1, max_length=120)
    role: Literal["agent", "lead"] = "agent"


@router.post("/desks/{desk_id}/agents", status_code=201)
def add_agent(desk_id: uuid.UUID, data: AgentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """An agent is named by their Nezal account's email; they see the desk's tickets once they sign in."""
    d = _desk(db, person, desk_id)
    email = data.email.strip().lower()
    if not EMAIL.match(email):
        raise problem(422, "invalid", "email")
    if any(a.email == email for a in d.agents):
        raise problem(409, "already_agent", "email")
    d.agents.append(Agent(org_id=person.org_id, email=email, name=data.name.strip(), role=data.role))
    db.commit()
    return desk_out(db, d, full=True)


@router.put("/agents/{agent_id}")
def update_agent(agent_id: uuid.UUID, data: AgentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = db.scalar(select(Agent).where(Agent.id == agent_id, Agent.org_id == person.org_id))
    if a is None:
        raise problem(404, "not_found")
    a.name, a.role = data.name.strip(), data.role
    db.commit()
    return desk_out(db, _desk(db, person, a.desk_id), full=True)


@router.delete("/agents/{agent_id}")
def remove_agent(agent_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Their tickets stay assigned to them until someone reassigns them (the queue shows them)."""
    a = db.scalar(select(Agent).where(Agent.id == agent_id, Agent.org_id == person.org_id))
    if a is None:
        raise problem(404, "not_found")
    desk_id = a.desk_id
    db.delete(a)
    db.commit()
    return desk_out(db, _desk(db, person, desk_id), full=True)


# ---------- request types and their forms ----------

class TypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    category_id: uuid.UUID | None = None
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    fields: list[dict] = Field(default_factory=list, max_length=30)
    approvers: list[dict] = Field(default_factory=list, max_length=10)
    is_active: bool = True
    position: int = Field(default=0, ge=0, le=1000)


def _apply_type(db: Session, person: Person, t: RequestType, data: TypeIn) -> None:
    name = clean(data.name)
    if not name:
        raise problem(422, "invalid", "name")
    q = select(RequestType.id).where(RequestType.desk_id == t.desk_id, func.lower(RequestType.name) == name.lower())
    if t.id:
        q = q.where(RequestType.id != t.id)
    if db.scalar(q):
        raise problem(409, "name_taken", "name")
    if data.category_id and not db.scalar(select(Category.id).where(Category.id == data.category_id,
                                                                    Category.desk_id == t.desk_id)):
        raise problem(422, "invalid", "category_id")
    t.name, t.description, t.category_id, t.priority = name, clean(data.description), data.category_id, data.priority
    before = [a["email"] for a in t.approvers or []]
    t.fields = check_fields(data.fields)
    t.approvers = check_approvers(data.approvers, t.fields)
    t.is_active, t.position = data.is_active, data.position
    after = [a["email"] for a in t.approvers]
    audit(db, person.org_id, person.email, who(person), "type.saved", name,
          **({"approvers": after, "approvers_before": before} if after != before else {}))


@router.post("/desks/{desk_id}/types", status_code=201)
def add_type(desk_id: uuid.UUID, data: TypeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    d = _desk(db, person, desk_id)
    t = RequestType(org_id=person.org_id, desk_id=d.id)
    _apply_type(db, person, t, data)
    db.add(t)
    db.commit()
    return type_out(t)


@router.put("/types/{type_id}")
def update_type(type_id: uuid.UUID, data: TypeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Changing a form changes new requests only: requests already made keep the answers as they were given."""
    t = db.scalar(select(RequestType).where(RequestType.id == type_id, RequestType.org_id == person.org_id))
    if t is None:
        raise problem(404, "not_found")
    _apply_type(db, person, t, data)
    db.commit()
    return type_out(t)


@router.get("/catalog")
def catalog(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """What a staff member can ask for: the active staff desks and their active request types, with the forms."""
    desks = db.scalars(select(Desk).where(Desk.org_id == person.org_id, Desk.is_active.is_(True), Desk.kind == "staff")
                       .order_by(Desk.name)).all()
    types = db.scalars(select(RequestType).where(RequestType.org_id == person.org_id, RequestType.is_active.is_(True))
                       .order_by(RequestType.position, RequestType.name)).all()
    return [{**desk_out(db, d), "types": [type_out(t) for t in types if t.desk_id == d.id]} for d in desks]


PRIORITY_ORDER = {p: i for i, p in enumerate(PRIORITIES)}
