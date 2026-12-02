"""/api/notifications: the bell. Notices are made with the emails (app/notify.py: tell)."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Notice, utcnow
from .api import problem, tenant_db

router = APIRouter(prefix="/api/notifications")

def _link(n: Notice) -> str:
    return f"/cards/{n.card_id}" if n.card_id else "/"


@router.get("")
def my_notices(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    mine = Notice.email == person.email.lower()
    unread = db.scalar(select(func.count()).select_from(Notice).where(mine, Notice.read_at.is_(None))) or 0
    items = db.scalars(select(Notice).where(mine).order_by(Notice.created_at.desc()).limit(30)).all()
    return {"unread": unread, "items": [{
        "id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body, "link": _link(n),
        "created_at": n.created_at.isoformat(), "read": n.read_at is not None} for n in items]}


@router.post("/read-all")
def read_all(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    db.execute(update(Notice).where(Notice.email == person.email.lower(), Notice.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return {"unread": 0}


@router.post("/{notice_id}/read")
def read_one(notice_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    n = db.scalar(select(Notice).where(Notice.id == notice_id, Notice.email == person.email.lower()))
    if n is None:
        raise problem(404, "not_found")
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()
    return {"ok": True}
