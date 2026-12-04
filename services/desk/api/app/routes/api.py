"""/api: shared helpers, health, and who is signed in."""

import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..config import get_settings
from ..db import session_for
from ..models import Agent, Business, Desk, Ticket
from ..service import clean, problem  # noqa: F401  (used by the other routes)

router = APIRouter(prefix="/api")

# Applications with a web address of their own; the others are not open yet.
WEB_APPLICATIONS = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


def tenant_db(person: Person = Depends(current_person)) -> Iterator[Session]:
    yield from session_for(person.org_id)


def who(person: Person) -> str:
    return (person.name or person.email)[:120]


def my_desks(db: Session, person: Person) -> dict[uuid.UUID, str]:
    """The desks this person works, with their role there ("admin" for administrators: every desk)."""
    if person.can_manage:
        return {d: "admin" for d in db.scalars(select(Desk.id).where(Desk.org_id == person.org_id))}
    rows = db.execute(select(Agent.desk_id, Agent.role).where(Agent.org_id == person.org_id,
                                                              Agent.email == person.email.lower())).all()
    return {d: r for d, r in rows}


def applications(person: Person) -> list[dict]:
    settings = get_settings()
    codes = [c for c in person.my_apps if c in WEB_APPLICATIONS] or [settings.application_code]
    return [{"code": c, "url": f"{settings.public_scheme}://{c}.{person.org_slug}.{settings.base_domain}/",
             "current": c == settings.application_code} for c in codes]


@router.get("/health")
def health():
    from sqlalchemy import text

    from ..db import SessionLocal
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={"code": "database_unreachable"}) from None
    return {"ok": True}


@router.get("/me")
def me(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    desks = my_desks(db, person)
    business = db.get(Business, person.org_id)
    waiting_approval = db.scalar(select(func.count()).select_from(Ticket).where(
        Ticket.org_id == person.org_id, Ticket.status == "approval",
        Ticket.approvals.contains([{"email": person.email.lower(), "decision": None}])))
    return {
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug,
                     "portal_enabled": business.portal_enabled if business else True},
        "role": person.role, "is_admin": person.can_manage, "is_agent": bool(desks),
        "desks": [str(d) for d in desks], "leads": [str(d) for d, r in desks.items() if r in ("lead", "admin")],
        "approvals_waiting": waiting_approval or 0,
        "expires": person.expires,
    }
