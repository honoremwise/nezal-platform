"""Projects: making and changing them, their members, sections, everything in them (for the list, board,
timeline and calendar views), and status updates."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import notify, richtext
from ..auth import Person, current_person
from ..models import Project, ProjectMember, Section, StatusUpdate, Task, TaskDependency, Team, utcnow
from ..service import (
    clean,
    counts_of,
    get_project,
    me,
    new_project,
    problem,
    project_out,
    project_progress,
    task_out,
    visible_projects,
    who,
)
from .api import tenant_db

router = APIRouter(prefix="/api")
Status = Literal["on_track", "at_risk", "off_track", "on_hold", "complete"]
View = Literal["overview", "list", "board", "timeline", "calendar", "dashboard"]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=100_000)
    team_id: uuid.UUID | None = None
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    owner_email: str | None = Field(default=None, max_length=254)
    start_date: date | None = None
    due_date: date | None = None
    is_private: bool = False
    default_view: View = "list"
    sections: list[str] | None = Field(default=None, max_length=30)  # only when making it


class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str | None = Field(default=None, max_length=160)
    role: Literal["owner", "editor", "commenter"] = "editor"


class MembersIn(BaseModel):
    members: list[MemberIn] = Field(max_length=200)


class SectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    index: int | None = Field(default=None, ge=0)


class StatusIn(BaseModel):
    status: Status
    title: str = Field(min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=100_000)


def _team(db: Session, person: Person, team_id: uuid.UUID | None) -> uuid.UUID | None:
    if team_id is None:
        return None
    t = db.get(Team, team_id)
    if t is None or t.org_id != person.org_id:
        raise problem(422, "invalid", "team_id")
    return t.id


def _check_dates(start: date | None, due: date | None) -> None:
    if start and due and due < start:
        raise problem(422, "due_before_start", "due_date")


def full(db: Session, person: Person, p: Project, role: str) -> dict:
    """The project with its members, sections, all its tasks (subtasks too) and dependencies, and its updates."""
    today = utcnow().date()
    members = db.scalars(select(ProjectMember).where(ProjectMember.project_id == p.id).order_by(ProjectMember.name)).all()
    sections = db.scalars(select(Section).where(Section.project_id == p.id).order_by(Section.position)).all()
    tasks = db.scalars(select(Task).where(Task.project_id == p.id).order_by(Task.position)).all()
    counts = counts_of(db, [t.id for t in tasks])
    deps = db.execute(select(TaskDependency.task_id, TaskDependency.blocked_by_id)
                      .where(TaskDependency.task_id.in_([t.id for t in tasks] or [uuid.uuid4()]))).all()
    updates = db.scalars(select(StatusUpdate).where(StatusUpdate.project_id == p.id).order_by(StatusUpdate.created_at.desc()).limit(20))
    team = db.get(Team, p.team_id) if p.team_id else None
    return {**project_out(db, p), "description": richtext.show(p.description), "my_role": role,
            "team": {"id": str(team.id), "name": team.name} if team else None,
            "members": [{"email": m.email, "name": m.name, "role": m.role} for m in members],
            "sections": [{"id": str(s.id), "name": s.name} for s in sections],
            "tasks": [task_out(t, today, counts, {p.id: p}, me(person)) for t in tasks],
            "dependencies": [{"task_id": str(a), "blocked_by_id": str(b)} for a, b in deps],
            "updates": [{"id": str(u.id), "status": u.status, "title": u.title, "body": richtext.show(u.body), "by": u.by_name,
                         "at": u.created_at.isoformat()} for u in updates]}


@router.get("/projects")
def list_projects(archived: bool = False, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    projects = visible_projects(db, person, archived)
    progress = project_progress(db, [p.id for p in projects])
    return [project_out(db, p, progress) for p in projects]


@router.post("/projects", status_code=201)
def add_project(data: ProjectIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Anyone in the business makes a project; they become its owner."""
    _check_dates(data.start_date, data.due_date)
    sections = tuple(s.strip()[:120] for s in (data.sections or []) if s.strip()) or ("To do", "Doing", "Done")
    p = new_project(db, person, data.name.strip(), _team(db, person, data.team_id), data.color, sections,
                    description=richtext.clean(data.description) if data.description and not richtext.is_empty(data.description) else None,
                    start_date=data.start_date, due_date=data.due_date)
    p.is_private, p.default_view = data.is_private, data.default_view
    db.commit()
    return full(db, person, p, "owner")


@router.get("/projects/{project_id}")
def get_one(project_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    p, role = get_project(db, person, project_id)
    return full(db, person, p, role)


@router.put("/projects/{project_id}")
def edit_project(project_id: uuid.UUID, data: ProjectIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    p, role = get_project(db, person, project_id, "manage")
    _check_dates(data.start_date, data.due_date)
    day = lambda d: d.strftime("%d %b %Y") if d else "no date"  # noqa: E731
    changes = []
    if data.name.strip() != p.name:
        changes.append(f"Name: {p.name} → {data.name.strip()}")
    if data.start_date != p.start_date:
        changes.append(f"Start date: {day(p.start_date)} → {day(data.start_date)}")
    if data.due_date != p.due_date:
        changes.append(f"Due date: {day(p.due_date)} → {day(data.due_date)}")
    new_owner = clean(data.owner_email.lower() if data.owner_email else None)
    if new_owner != p.owner_email:
        changes.append(f"Owner: {p.owner_email or 'nobody'} → {new_owner or 'nobody'}")
    old_name = p.name
    p.name, p.team_id = data.name.strip(), _team(db, person, data.team_id)
    p.description = richtext.clean(data.description) if data.description and not richtext.is_empty(data.description) else None
    if data.color:
        p.color = data.color
    p.owner_email = clean(data.owner_email.lower() if data.owner_email else None)
    p.start_date, p.due_date, p.is_private, p.default_view = data.start_date, data.due_date, data.is_private, data.default_view
    if changes:
        _tell_members(db, person, p, "project_changed", f"{who(person)} changed {old_name}",
                      [f"{who(person)} changed the project {old_name}:", *changes])
    db.commit()
    return full(db, person, p, role)


def _tell_members(db: Session, person: Person, p: Project, kind: str, subject: str, lines: list[str]) -> None:
    """The project's members (and its owner) hear what changed, in their Inbox and by email."""
    people = {m.email for m in db.scalars(select(ProjectMember).where(ProjectMember.project_id == p.id))}
    people |= {p.owner_email} if p.owner_email else set()
    text = "\n".join(lines)
    for email in people - {me(person)}:
        notify.tell(db, p.org_id, email, subject, f"{text}\n\n{notify.link(person.org_slug, f'/projects/{p.id}/overview')}", kind,
                    project_id=p.id, by=who(person))


@router.post("/projects/{project_id}/archive")
def archive_project(project_id: uuid.UUID, archived: bool = True, person: Person = Depends(current_person),
                    db: Session = Depends(tenant_db)):
    p, role = get_project(db, person, project_id, "manage")
    if p.is_archived != archived:
        _tell_members(db, person, p, "project_archived" if archived else "project_restored",
                      f"{who(person)} {'archived' if archived else 'restored'} {p.name}",
                      [f"{who(person)} {'archived' if archived else 'restored'} the project {p.name}."])
    p.is_archived = archived
    db.commit()
    return full(db, person, p, role)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    p, _ = get_project(db, person, project_id, "manage")
    db.delete(p)
    db.commit()


@router.put("/projects/{project_id}/members")
def set_members(project_id: uuid.UUID, data: MembersIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The whole list of members. A project keeps at least one owner. New members hear about it."""
    p, role = get_project(db, person, project_id, "manage")
    wanted = {}
    for m in data.members:
        email = m.email.strip().lower()
        if "@" not in email:
            raise problem(422, "invalid_email", "members")
        wanted[email] = m
    if not any(m.role == "owner" for m in wanted.values()):
        raise problem(422, "project_needs_owner", "members")
    old = {m.email: m for m in db.scalars(select(ProjectMember).where(ProjectMember.project_id == p.id))}
    for email, m in wanted.items():
        row = old.get(email)
        if row is None:
            db.add(ProjectMember(org_id=p.org_id, project_id=p.id, email=email, name=(m.name or email.split("@")[0])[:160], role=m.role))
            if email != me(person):
                notify.tell(db, p.org_id, email, f"{who(person)} added you to {p.name}",
                            f"{who(person)} added you to the project {p.name}.\n\n{notify.link(person.org_slug, f'/projects/{p.id}')}",
                            "project_added", project_id=p.id, by=who(person))
        else:
            row.role = m.role
            if m.name:
                row.name = m.name[:160]
    for email, row in old.items():
        if email not in wanted:
            db.delete(row)
    db.commit()
    return full(db, person, p, role)


# ---------- sections ----------

@router.post("/projects/{project_id}/sections", status_code=201)
def add_section(project_id: uuid.UUID, data: SectionIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    p, role = get_project(db, person, project_id, "edit")
    rows = list(db.scalars(select(Section).where(Section.project_id == p.id).order_by(Section.position)))
    s = Section(org_id=p.org_id, project_id=p.id, name=data.name.strip(), position=0)
    db.add(s)
    rows.insert(len(rows) if data.index is None else min(data.index, len(rows)), s)
    for i, r in enumerate(rows):
        r.position = float(i)
    db.commit()
    return full(db, person, p, role)


@router.patch("/sections/{section_id}")
def edit_section(section_id: uuid.UUID, data: SectionIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = db.get(Section, section_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    p, role = get_project(db, person, s.project_id, "edit")
    s.name = data.name.strip()
    if data.index is not None:
        rows = [r for r in db.scalars(select(Section).where(Section.project_id == p.id).order_by(Section.position)) if r.id != s.id]
        rows.insert(min(data.index, len(rows)), s)
        for i, r in enumerate(rows):
            r.position = float(i)
    db.commit()
    return full(db, person, p, role)


@router.delete("/sections/{section_id}")
def delete_section(section_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Its tasks move to the first other section (or stay without a section)."""
    s = db.get(Section, section_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    p, role = get_project(db, person, s.project_id, "edit")
    other = db.scalar(select(Section).where(Section.project_id == p.id, Section.id != s.id).order_by(Section.position).limit(1))
    top = db.scalar(select(func.max(Task.position)).where(Task.project_id == p.id, Task.section_id == (other.id if other else None))) or 0
    for i, t in enumerate(db.scalars(select(Task).where(Task.section_id == s.id).order_by(Task.position))):
        t.section_id, t.position = (other.id if other else None), top + 1 + i
    db.delete(s)
    db.commit()
    return full(db, person, p, role)


# ---------- status updates ----------

@router.post("/projects/{project_id}/status", status_code=201)
def post_status(project_id: uuid.UUID, data: StatusIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The owner (or an editor) says how the project is going; its members hear about it."""
    p, role = get_project(db, person, project_id, "edit")
    body = richtext.clean(data.body) if data.body and not richtext.is_empty(data.body) else None
    db.add(StatusUpdate(org_id=p.org_id, project_id=p.id, status=data.status, title=data.title.strip(), body=body,
                        by_email=me(person), by_name=who(person)))
    old_status = p.status
    p.status = data.status
    status = lambda x: (x or "no status").replace("_", " ")  # noqa: E731
    _tell_members(db, person, p, "status_update", f"{p.name}: {data.title.strip()}",
                  [f"{who(person)} posted a status update on {p.name}"
                   + (f" ({status(old_status)} → {status(data.status)}):" if old_status != data.status else f" ({status(data.status)}):"),
                   richtext.plain(body or "")[:400]])
    db.commit()
    return full(db, person, p, role)
