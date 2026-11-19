"""The bell: what each person needs to know or act on (the same notices as the emails, plus announcements)."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Notification
from ..notify import ROLE_HR, ROLE_OWNER
from .api import problem, tenant_db

router = APIRouter(prefix="/api")
SHOWN = 40


def _mine(person: Person):
    """Notices for this person, and those for HR when they handle HR (people or pay)."""
    me = (person.email or "").lower()
    mine = [me]
    if person.can_manage and (person.can("people") or person.can("pay")):
        mine.append(ROLE_HR)
    if person.role == "owner":
        mine.append(ROLE_OWNER)
    return Notification.recipient.in_(mine)


def _read(n: Notification, person: Person) -> bool:
    return (person.email or "").lower() in (n.read_by or [])


@router.get("/notifications")
def notifications(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Notification).where(Notification.org_id == person.org_id, _mine(person))
                      .order_by(Notification.created_at.desc()).limit(200)).all()
    unread = sum(1 for n in rows if not _read(n, person))
    return {"unread": unread, "items": [{"id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body, "link": n.link,
                                         "created_at": n.created_at.isoformat(), "read": _read(n, person),
                                         "for_hr": n.recipient == ROLE_HR, "for_owner": n.recipient == ROLE_OWNER}
                                        for n in rows[:SHOWN]]}


def _mark(n: Notification, person: Person) -> None:
    me = (person.email or "").lower()
    if me and me not in (n.read_by or []):
        n.read_by = [*(n.read_by or []), me][-50:]


@router.post("/notifications/{notification_id}/read")
def read_one(notification_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    n = db.scalar(select(Notification).where(Notification.id == notification_id, Notification.org_id == person.org_id, _mine(person)))
    if n is None:
        raise problem(404, "not_found")
    _mark(n, person)
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def read_all(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    for n in db.scalars(select(Notification).where(Notification.org_id == person.org_id, _mine(person))
                        .order_by(Notification.created_at.desc()).limit(200)):
        _mark(n, person)
    db.commit()
    return {"ok": True}
