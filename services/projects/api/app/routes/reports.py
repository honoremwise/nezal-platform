"""Analytics: one project's dashboard, and reporting across the projects a person can see (tasks done and still
open, late and coming due, by section, person and priority, what was finished each week, and scope against work
done over time). Counted on top-level tasks, as the projects' progress is."""

import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Person as Member, Project, ProjectMember, Section, Task
from ..service import get_project, visible_projects
from .api import tenant_db
from .. import worker
from ..config import get_settings

router = APIRouter(prefix="/api")
PRIORITIES = ("high", "medium", "low")


def _day(d: datetime | date | None) -> date | None:
    if d is None:
        return None
    return d.astimezone(ZoneInfo(get_settings().timezone)).date() if isinstance(d, datetime) else d


def _names(db: Session, org_id: uuid.UUID, project_ids: list[uuid.UUID]) -> dict[str, str]:
    names = {e: n for e, n in db.execute(select(ProjectMember.email, ProjectMember.name).where(ProjectMember.project_id.in_(project_ids or [uuid.uuid4()])))}
    names |= {m.email: m.name for m in db.scalars(select(Member).where(Member.org_id == org_id))}
    return names


def analyse(tasks: list[Task], today: date, weeks: int, names: dict[str, str]) -> dict:
    monday = today - timedelta(days=today.weekday())
    starts = [monday - timedelta(weeks=weeks - 1 - i) for i in range(weeks)]
    open_ = [t for t in tasks if not t.completed]
    done = [t for t in tasks if t.completed]
    overdue = [t for t in open_ if t.due_date and t.due_date < today]
    sunday = monday + timedelta(days=6)

    finished = Counter()
    created = Counter()
    for t in tasks:
        c = _day(t.created_at)
        if c and c >= starts[0]:
            created[(c - starts[0]).days // 7] += 1
        f = _day(t.completed_at) if t.completed else None
        if f and f >= starts[0]:
            finished[(f - starts[0]).days // 7] += 1
    scope, work = [], []
    for s in starts:
        end = s + timedelta(days=6)
        scope.append(sum(1 for t in tasks if (_day(t.created_at) or today) <= end))
        work.append(sum(1 for t in done if (_day(t.completed_at) or today) <= end))
    took = [(_day(t.completed_at) - _day(t.created_at)).days for t in done
            if t.completed_at and _day(t.completed_at) >= starts[0]]

    people: dict[str, dict] = defaultdict(lambda: {"open": 0, "overdue": 0, "done": 0})
    for t in tasks:
        who = t.assignee_email or ""
        key = "done" if t.completed else "open"
        people[who][key] += 1
        if t in overdue:
            people[who]["overdue"] += 1
    by_person = sorted(({"email": e or None, "name": names.get(e, e.split("@")[0]) if e else None, **v} for e, v in people.items()),
                       key=lambda r: (-r["open"], -r["done"]))[:12]
    return {
        "summary": {"total": len(tasks), "done": len(done), "open": len(open_), "overdue": len(overdue),
                    "due_this_week": sum(1 for t in open_ if t.due_date and today <= t.due_date <= sunday),
                    "progress": round(100 * len(done) / len(tasks)) if tasks else 0,
                    "days_to_finish": round(sum(took) / len(took), 1) if took else None},
        "weeks": [s.isoformat() for s in starts],
        "finished": [finished[i] for i in range(weeks)],
        "created": [created[i] for i in range(weeks)],
        "scope": scope, "work": work,
        "by_person": by_person,
        "by_priority": [{"priority": p, "open": sum(1 for t in open_ if (t.priority or None) == p)} for p in (*PRIORITIES, None)],
        "due": {"overdue": len(overdue),
                "this_week": sum(1 for t in open_ if t.due_date and today <= t.due_date <= sunday),
                "next_week": sum(1 for t in open_ if t.due_date and sunday < t.due_date <= sunday + timedelta(days=7)),
                "later": sum(1 for t in open_ if t.due_date and t.due_date > sunday + timedelta(days=7)),
                "no_date": sum(1 for t in open_ if not t.due_date)},
    }


@router.get("/projects/{project_id}/analytics")
def project_analytics(project_id: uuid.UUID, weeks: int = Query(12, ge=4, le=52), person: Person = Depends(current_person),
                      db: Session = Depends(tenant_db)):
    p, _ = get_project(db, person, project_id)
    tasks = list(db.scalars(select(Task).where(Task.project_id == p.id, Task.parent_id.is_(None))))
    out = analyse(tasks, worker.today_here(), weeks, _names(db, p.org_id, [p.id]))
    sections = db.scalars(select(Section).where(Section.project_id == p.id).order_by(Section.position)).all()
    out["by_section"] = [{"id": str(s.id), "name": s.name,
                          "open": sum(1 for t in tasks if t.section_id == s.id and not t.completed),
                          "done": sum(1 for t in tasks if t.section_id == s.id and t.completed)} for s in sections]
    return out


@router.get("/reporting")
def reporting(weeks: int = Query(12, ge=4, le=52), person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Across every project the person can see (not archived)."""
    projects = visible_projects(db, person)
    ids = [p.id for p in projects]
    tasks = list(db.scalars(select(Task).where(Task.project_id.in_(ids or [uuid.uuid4()]), Task.parent_id.is_(None))))
    today = worker.today_here()
    out = analyse(tasks, today, weeks, _names(db, person.org_id, ids))
    per = defaultdict(list)
    for t in tasks:
        per[t.project_id].append(t)
    out["projects"] = sorted(({
        "id": str(p.id), "name": p.name, "color": p.color, "status": p.status, "owner_email": p.owner_email,
        "due_date": p.due_date.isoformat() if p.due_date else None,
        "total": len(per[p.id]), "done": sum(1 for t in per[p.id] if t.completed),
        "overdue": sum(1 for t in per[p.id] if not t.completed and t.due_date and t.due_date < today),
        "progress": round(100 * sum(1 for t in per[p.id] if t.completed) / len(per[p.id])) if per[p.id] else 0,
    } for p in projects), key=lambda r: (-r["overdue"], r["name"]))
    return out
