"""/api/inbox: what happened on the tasks and projects a person follows. Items are made with the emails
(app/notify.py: tell). Archived items leave the Inbox but stay in its Archive."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Notice, Project, Task, utcnow
from .api import problem, tenant_db

router = APIRouter(prefix="/api/inbox")


def _link(n: Notice) -> str:
    if n.task_id:
        return f"/tasks/{n.task_id}"
    return f"/projects/{n.project_id}/overview" if n.project_id else "/"


@router.get("")
def inbox(archived: bool = False, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    mine = Notice.email == person.email.lower()
    unread = db.scalar(select(func.count()).select_from(Notice).where(mine, Notice.read_at.is_(None), Notice.archived_at.is_(None))) or 0
    rows = db.scalars(select(Notice).where(mine, Notice.archived_at.is_not(None) if archived else Notice.archived_at.is_(None))
                      .order_by(Notice.created_at.desc()).limit(100)).all()
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.id.in_({n.task_id for n in rows if n.task_id} or {uuid.uuid4()})))}
    projects = {p.id: p for p in db.scalars(select(Project).where(Project.id.in_(
        {n.project_id for n in rows if n.project_id} | {t.project_id for t in tasks.values() if t.project_id} or {uuid.uuid4()})))}
    out = []
    for n in rows:
        t = tasks.get(n.task_id) if n.task_id else None
        p = projects.get(n.project_id or (t.project_id if t else None))
        out.append({"id": str(n.id), "kind": n.kind, "title": n.title, "body": n.body, "by": n.by_name, "link": _link(n),
                    "created_at": n.created_at.isoformat(), "read": n.read_at is not None,
                    "task": {"id": str(t.id), "name": t.name, "completed": t.completed} if t else None,
                    "project": {"id": str(p.id), "name": p.name, "color": p.color} if p else None})
    return {"unread": unread, "items": out}


@router.post("/read-all")
def read_all(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    db.execute(update(Notice).where(Notice.email == person.email.lower(), Notice.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()
    return {"unread": 0}


@router.post("/archive-all")
def archive_all(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    now = utcnow()
    db.execute(update(Notice).where(Notice.email == person.email.lower(), Notice.archived_at.is_(None))
               .values(archived_at=now, read_at=func.coalesce(Notice.read_at, now)))
    db.commit()
    return {"unread": 0}


def _mine(db: Session, person: Person, notice_id: uuid.UUID) -> Notice:
    n = db.scalar(select(Notice).where(Notice.id == notice_id, Notice.email == person.email.lower()))
    if n is None:
        raise problem(404, "not_found")
    return n


@router.post("/{notice_id}/read")
def read_one(notice_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    n = _mine(db, person, notice_id)
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()
    return {"ok": True}


@router.post("/{notice_id}/archive")
def archive_one(notice_id: uuid.UUID, archived: bool = True, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    n = _mine(db, person, notice_id)
    n.archived_at = utcnow() if archived else None
    n.read_at = n.read_at or utcnow()
    db.commit()
    return {"ok": True}
