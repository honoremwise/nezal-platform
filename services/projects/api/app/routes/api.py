"""/api: health, who is signed in, the people of the business, teams, and search."""

import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..config import get_settings
from ..db import session_for
from ..models import COLORS, Notice, Person as Member, Project, Task, Team, utcnow
from ..service import clean, counts_of, me as me_email, problem, task_out, visible_projects

router = APIRouter(prefix="/api")

# Applications with a web address of their own; the others are not open yet.
WEB_APPLICATIONS = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


def tenant_db(person: Person = Depends(current_person)) -> Iterator[Session]:
    yield from session_for(person.org_id)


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
    unread = db.scalar(select(func.count()).select_from(Notice).where(Notice.email == me_email(person), Notice.read_at.is_(None),
                                                                      Notice.archived_at.is_(None))) or 0
    return {
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug},
        "role": person.role, "is_admin": person.can_manage, "unread": unread, "expires": person.expires,
    }


@router.get("/people")
def people(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Everyone who has opened Projects in this business: who tasks can be given to."""
    rows = db.scalars(select(Member).where(Member.org_id == person.org_id, Member.is_active.is_(True)).order_by(Member.name))
    return [{"email": m.email, "name": m.name} for m in rows]


# ---------- teams ----------

class TeamIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")


def team_out(t: Team, projects: list[Project]) -> dict:
    return {"id": str(t.id), "name": t.name, "description": t.description, "color": t.color,
            "projects": [{"id": str(p.id), "name": p.name, "color": p.color, "status": p.status} for p in projects]}


@router.get("/teams")
def teams(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The teams, each with the projects the person can see; projects without a team come last as "Other"."""
    projects = visible_projects(db, person)
    rows = db.scalars(select(Team).where(Team.org_id == person.org_id).order_by(Team.position, Team.name)).all()
    out = [team_out(t, [p for p in projects if p.team_id == t.id]) for t in rows]
    loose = [p for p in projects if p.team_id is None]
    if loose:
        out.append({"id": None, "name": "", "description": None, "color": COLORS[-1],
                    "projects": [{"id": str(p.id), "name": p.name, "color": p.color, "status": p.status} for p in loose]})
    return out


@router.post("/teams", status_code=201)
def add_team(data: TeamIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    n = db.scalar(select(func.count()).select_from(Team).where(Team.org_id == person.org_id)) or 0
    t = Team(org_id=person.org_id, name=data.name.strip(), description=clean(data.description),
             color=data.color or COLORS[(n * 3) % len(COLORS)], position=n)
    db.add(t)
    db.commit()
    return team_out(t, [])


@router.patch("/teams/{team_id}")
def edit_team(team_id: uuid.UUID, data: TeamIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    t = db.get(Team, team_id)
    if t is None or t.org_id != person.org_id:
        raise problem(404, "not_found")
    t.name, t.description = data.name.strip(), clean(data.description)
    if data.color:
        t.color = data.color
    db.commit()
    return team_out(t, [p for p in visible_projects(db, person) if p.team_id == t.id])


@router.get("/search")
def search(q: str, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Projects and tasks whose name holds these words (tasks of visible projects, and my own private tasks)."""
    q = q.strip()[:80]
    if not q:
        return {"projects": [], "tasks": []}
    projects = {p.id: p for p in visible_projects(db, person)}
    found_projects = [p for p in projects.values() if q.lower() in p.name.lower()][:5]
    mine = me_email(person)
    rows = db.scalars(select(Task).where(Task.org_id == person.org_id, Task.name.ilike(f"%{q}%"),
                                         (Task.project_id.in_(list(projects) or [uuid.uuid4()]))
                                         | (Task.project_id.is_(None) & ((Task.assignee_email == mine) | (Task.created_by == mine))))
                      .order_by(Task.completed, Task.updated_at.desc()).limit(15)).all()
    today = utcnow().date()
    counts = counts_of(db, [t.id for t in rows])
    return {"projects": [{"id": str(p.id), "name": p.name, "color": p.color} for p in found_projects],
            "tasks": [task_out(t, today, counts, projects, mine) for t in rows]}
