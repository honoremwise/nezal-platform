"""Who is online, and the sign-ins page for the company's owners and administrators (with signing someone out).

A person counts as online while one of their browsers has been active in the last ONLINE_MINUTES (the screens
check in every minute while open). Signing someone out ends their Nezal HR sign-in at once, and they must type
their password again to come back.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import MANAGERS, Person, current_person
from ..models import Employee, HrSession, utcnow
from .api import problem, tenant_db, who

router = APIRouter(prefix="/api")

ONLINE_MINUTES = 3
HISTORY_DAYS = 30


def _owner(person: Person) -> None:
    if person.role not in MANAGERS:
        raise problem(403, "owners_only")


def _online_since():
    return utcnow() - timedelta(minutes=ONLINE_MINUTES)


@router.get("/presence")
def presence(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Employee ids of the people online now (this call also counts as this person being active)."""
    emails = db.scalars(select(func.lower(HrSession.email)).where(
        HrSession.org_id == person.org_id, HrSession.ended_at.is_(None), HrSession.last_seen >= _online_since()).distinct()).all()
    if not emails:
        return {"online": []}
    ids = db.scalars(select(Employee.id).where(Employee.org_id == person.org_id, func.lower(Employee.email).in_(emails),
                                               Employee.status == "active")).all()
    return {"online": [str(i) for i in ids]}


def _device(agent: str | None) -> str:
    a = (agent or "").lower()
    browser = next((name for key, name in (("edg/", "Edge"), ("opr/", "Opera"), ("firefox", "Firefox"), ("chrome", "Chrome"),
                                            ("safari", "Safari")) if key in a), "Browser")
    system = next((name for key, name in (("android", "Android"), ("iphone", "iPhone"), ("ipad", "iPad"), ("windows", "Windows"),
                                           ("mac os", "Mac"), ("linux", "Linux")) if key in a), "")
    return f"{browser} on {system}" if system else browser


@router.get("/sessions")
def list_sessions(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _owner(person)
    since = utcnow() - timedelta(days=HISTORY_DAYS)
    rows = db.scalars(select(HrSession).where(HrSession.org_id == person.org_id, HrSession.last_seen >= since)
                      .order_by(HrSession.last_seen.desc()).limit(500)).all()
    emails = {r.email.lower() for r in rows}
    people = {e.email.lower(): e for e in db.scalars(select(Employee).where(
        Employee.org_id == person.org_id, func.lower(Employee.email).in_(emails)))} if emails else {}
    online = _online_since()
    out = []
    for r in rows:
        e = people.get(r.email.lower())
        out.append({"id": str(r.id), "user_id": str(r.user_id), "name": r.name, "email": r.email,
                    "employee_id": str(e.id) if e else None, "job_title": e.job_title if e else None,
                    "photo": f"/api/employees/{e.id}/photo?v={int(e.photo_at.timestamp())}" if e and e.photo_at else None,
                    "device": _device(r.user_agent), "ip": r.ip, "signed_in_at": r.created_at.isoformat(),
                    "last_seen": r.last_seen.isoformat(), "ended_at": r.ended_at.isoformat() if r.ended_at else None,
                    "ended_by": r.ended_by, "online": r.ended_at is None and r.last_seen >= online,
                    "current": str(r.id) == person.sid})
    return out


def _end(db: Session, person: Person, rows: list[HrSession]) -> int:
    now = utcnow()
    for r in rows:
        r.ended_at, r.ended_by = now, who(person)
    db.commit()
    return len(rows)


@router.post("/sessions/{session_id}/end")
def end_session(session_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    _owner(person)
    s = db.scalar(select(HrSession).where(HrSession.id == session_id, HrSession.org_id == person.org_id))
    if s is None:
        raise problem(404, "not_found")
    if s.user_id == person.user_id:
        raise problem(409, "not_yourself")  # use Sign out for your own
    return {"ended": _end(db, person, [s] if s.ended_at is None else [])}


@router.post("/sessions/users/{user_id}/end")
def end_everywhere(user_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Sign this person out on every browser."""
    _owner(person)
    if user_id == person.user_id:
        raise problem(409, "not_yourself")
    rows = db.scalars(select(HrSession).where(HrSession.org_id == person.org_id, HrSession.user_id == user_id,
                                              HrSession.ended_at.is_(None))).all()
    if not rows:  # nothing open: still record it, so a sign-in in progress has to type the password again
        last = db.scalar(select(HrSession).where(HrSession.org_id == person.org_id, HrSession.user_id == user_id)
                         .order_by(HrSession.last_seen.desc()).limit(1))
        if last is None:
            raise problem(404, "not_found")
        last.ended_at, last.ended_by = utcnow(), who(person)
        db.commit()
        return {"ended": 0}
    return {"ended": _end(db, person, rows)}
