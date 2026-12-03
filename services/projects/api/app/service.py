"""The rules of Nezal Projects: who may see and change a project or a task, the shape tasks are sent in, My Tasks
buckets, followers and the story of a task, project progress, and goal progress."""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .auth import Person as Signed
from .models import (
    COLORS,
    Goal,
    GoalProject,
    GoalUpdate,
    Project,
    ProjectMember,
    Section,
    StatusUpdate,
    Story,
    Task,
    TaskDependency,
    Team,
    utcnow,
)

DEFAULT_SECTIONS = ("To do", "Doing", "Done")


def problem(status: int, code: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {})})


def unchanged(current: dict, was: dict | None, wanted: dict) -> None:
    """A change made offline: refuse it (409, with the version on the server now) when someone else changed one of
    the same fields since the person saw it, so the person can choose which version to keep."""
    if not was:
        return

    def same(a, b) -> bool:
        norm = lambda v: None if v in ("", [], None) else (str(v) if not isinstance(v, (bool, list)) else v)  # noqa: E731
        return norm(a) == norm(b)

    clashes = [k for k, before in was.items()
               if k in current and not same(current[k], before) and not same(current[k], wanted.get(k))]
    if clashes:
        raise HTTPException(status_code=409, detail={"code": "changed_meanwhile", "fields": clashes, "current": current})


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def who(person: Signed) -> str:
    return (person.name or person.email)[:160]


def me(person: Signed) -> str:
    return person.email.lower()


# ---------- who may do what ----------

def project_role(db: Session, person: Signed, project: Project) -> str | None:
    """admin (business owners, administrators, Projects managers), owner, editor, commenter, or None.
    In a public project everyone in the business is at least an editor."""
    if project.org_id != person.org_id:
        return None
    if person.can_manage:
        return "admin"
    role = db.scalar(select(ProjectMember.role).where(ProjectMember.project_id == project.id, ProjectMember.email == me(person)))
    return role or (None if project.is_private else "editor")


def get_project(db: Session, person: Signed, project_id: uuid.UUID, need: str = "read") -> tuple[Project, str]:
    """need: read, comment, edit (tasks and sections), manage (the project itself, members). 404 when not visible."""
    project = db.get(Project, project_id)
    role = project_role(db, person, project) if project is not None else None
    if role is None:
        raise problem(404, "not_found")
    if need == "edit" and role == "commenter":
        raise problem(403, "commenters_only_comment")
    if need == "manage" and role not in ("admin", "owner"):
        raise problem(403, "project_owners_only")
    return project, role


def visible_projects(db: Session, person: Signed, archived: bool = False) -> list[Project]:
    query = select(Project).where(Project.org_id == person.org_id, Project.is_archived.is_(archived))
    if not person.can_manage:
        mine = select(ProjectMember.project_id).where(ProjectMember.email == me(person))
        query = query.where(or_(Project.is_private.is_(False), Project.id.in_(mine)))
    return list(db.scalars(query.order_by(Project.name)))


def get_task(db: Session, person: Signed, task_id: uuid.UUID, need: str = "read") -> tuple[Task, str]:
    """A task and what the person may do with it. A task without a project belongs to its assignee, its creator
    and its followers."""
    task = db.get(Task, task_id)
    if task is None or task.org_id != person.org_id:
        raise problem(404, "not_found")
    if task.project_id:
        _, role = get_project(db, person, task.project_id, need)
        return task, role
    if me(person) not in {task.assignee_email, task.created_by, *(task.followers or [])} and not person.can_manage:
        raise problem(404, "not_found")
    return task, "editor"


# ---------- making things ----------

def new_project(db: Session, person: Signed, name: str, team_id: uuid.UUID | None, color: str | None = None,
                sections: tuple[str, ...] = DEFAULT_SECTIONS, **extra) -> Project:
    count = db.scalar(select(func.count()).select_from(Project).where(Project.org_id == person.org_id)) or 0
    project = Project(org_id=person.org_id, team_id=team_id, name=name, color=color or COLORS[count % len(COLORS)], icon="list",
                      owner_email=me(person), created_by=me(person), is_private=False, is_archived=False,
                      default_view="list", **extra)
    db.add(project)
    db.flush()
    db.add(ProjectMember(org_id=person.org_id, project_id=project.id, email=me(person), name=who(person), role="owner"))
    for i, s in enumerate(sections):
        db.add(Section(org_id=person.org_id, project_id=project.id, name=s, position=float(i)))
    db.flush()
    return project


def starter(db: Session, org_id: uuid.UUID, person: Signed) -> None:
    """A new business starts with one team; its people make the projects."""
    db.add(Team(org_id=org_id, name="Company", description="Everyone's projects.", color=COLORS[8], position=0))


def story(db: Session, task: Task, kind: str, text: str, by_email: str, by_name: str, id: uuid.UUID | None = None) -> Story:
    s = Story(org_id=task.org_id, task_id=task.id, kind=kind, text=text, by_email=by_email, by_name=by_name, likes=[])
    if id is not None:
        s.id = id
    db.add(s)
    return s


def activity(db: Session, task: Task, person: Signed, text: str) -> None:
    story(db, task, "activity", text, me(person), who(person))


def follow(task: Task, *emails: str | None) -> None:
    current = list(task.followers or [])
    for e in emails:
        if e and e.lower() not in current:
            current.append(e.lower())
    task.followers = current


def next_position(db: Session, project_id: uuid.UUID | None, section_id: uuid.UUID | None, top: bool = False) -> float:
    q = select(func.min(Task.position) if top else func.max(Task.position)).where(
        Task.project_id == project_id, Task.section_id == section_id, Task.parent_id.is_(None))
    v = db.scalar(q)
    return (v - 1.0 if top else v + 1.0) if v is not None else 0.0


def place(db: Session, task: Task, section_id: uuid.UUID | None, index: int | None) -> None:
    """Put the task at index among the others of its section (at the end when index is None) and renumber them."""
    others = list(db.scalars(select(Task).where(Task.project_id == task.project_id, Task.section_id == section_id,
                                                Task.parent_id.is_(None), Task.id != task.id).order_by(Task.position)))
    index = len(others) if index is None else max(0, min(index, len(others)))
    others.insert(index, task)
    task.section_id = section_id
    for i, t in enumerate(others):
        t.position = float(i)


def place_mine(db: Session, task: Task, email: str, bucket: str, index: int | None) -> None:
    """The same in someone's My Tasks bucket."""
    others = [t for t in db.scalars(select(Task).where(Task.org_id == task.org_id, Task.assignee_email == email, Task.id != task.id,
                                                      Task.completed.is_(False)).order_by(Task.my_position))
              if bucket_of(t, utcnow().date()) == bucket]
    index = len(others) if index is None else max(0, min(index, len(others)))
    others.insert(index, task)
    task.my_bucket = bucket
    for i, t in enumerate(others):
        t.my_position = float(i)


def bucket_of(task: Task, today: date) -> str:
    """Where a task shows in My Tasks: due today or late moves to Today on its own; otherwise where its assignee put it."""
    if not task.completed and task.due_date and task.due_date <= today and task.my_bucket != "today":
        return "today"
    return task.my_bucket or "recent"


# ---------- sending tasks ----------

def counts_of(db: Session, ids: list[uuid.UUID]) -> dict:
    """Subtasks (all, done), comments and dependencies of these tasks."""
    out: dict = defaultdict(lambda: {"subtasks": 0, "subtasks_done": 0, "comments": 0, "blocked": False})
    if not ids:
        return out
    for pid, done, n in db.execute(select(Task.parent_id, Task.completed, func.count()).where(Task.parent_id.in_(ids))
                                   .group_by(Task.parent_id, Task.completed)):
        out[pid]["subtasks"] += n
        if done:
            out[pid]["subtasks_done"] += n
    for tid, n in db.execute(select(Story.task_id, func.count()).where(Story.task_id.in_(ids), Story.kind == "comment")
                             .group_by(Story.task_id)):
        out[tid]["comments"] = n
    blocking = db.execute(select(TaskDependency.task_id).join(Task, Task.id == TaskDependency.blocked_by_id)
                          .where(TaskDependency.task_id.in_(ids), Task.completed.is_(False)))
    for (tid,) in blocking:
        out[tid]["blocked"] = True
    return out


def task_out(t: Task, today: date, counts: dict | None = None, projects: dict | None = None, viewer: str | None = None) -> dict:
    c = (counts or {}).get(t.id) or {"subtasks": 0, "subtasks_done": 0, "comments": 0, "blocked": False}
    p = (projects or {}).get(t.project_id)
    return {
        "id": str(t.id), "name": t.name, "completed": t.completed, "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "assignee_email": t.assignee_email, "start_date": t.start_date.isoformat() if t.start_date else None,
        "due_date": t.due_date.isoformat() if t.due_date else None, "priority": t.priority, "is_milestone": t.is_milestone,
        "project_id": str(t.project_id) if t.project_id else None, "section_id": str(t.section_id) if t.section_id else None,
        "parent_id": str(t.parent_id) if t.parent_id else None, "position": t.position,
        "project": {"id": str(p.id), "name": p.name, "color": p.color} if p else None,
        "tags": t.tags or [], "likes": len(t.likes or []), "liked": bool(viewer and viewer in (t.likes or [])),
        "followers": t.followers or [], "my_bucket": bucket_of(t, today),
        "overdue": bool(t.due_date and not t.completed and t.due_date < today),
        "due_soon": bool(t.due_date and not t.completed and 0 <= (t.due_date - today).days <= 2),
        "subtask_count": c["subtasks"], "subtasks_done": c["subtasks_done"], "comments": c["comments"], "blocked": c["blocked"],
        "created_at": t.created_at.isoformat(),
    }


def project_progress(db: Session, ids: list[uuid.UUID]) -> dict:
    """Top-level tasks of each project: how many, how many done."""
    out: dict = defaultdict(lambda: {"total": 0, "done": 0})
    if not ids:
        return out
    for pid, done, n in db.execute(select(Task.project_id, Task.completed, func.count())
                                   .where(Task.project_id.in_(ids), Task.parent_id.is_(None))
                                   .group_by(Task.project_id, Task.completed)):
        out[pid]["total"] += n
        if done:
            out[pid]["done"] += n
    return out


def project_out(db: Session, p: Project, progress: dict | None = None, today: date | None = None) -> dict:
    pr = (progress if progress is not None else project_progress(db, [p.id]))[p.id]
    latest = db.scalar(select(StatusUpdate).where(StatusUpdate.project_id == p.id).order_by(StatusUpdate.created_at.desc()).limit(1))
    return {"id": str(p.id), "name": p.name, "color": p.color, "icon": p.icon, "team_id": str(p.team_id) if p.team_id else None,
            "owner_email": p.owner_email, "start_date": p.start_date.isoformat() if p.start_date else None,
            "due_date": p.due_date.isoformat() if p.due_date else None, "status": p.status, "is_private": p.is_private,
            "is_archived": p.is_archived, "default_view": p.default_view, "task_count": pr["total"], "tasks_done": pr["done"],
            "progress": round(100 * pr["done"] / pr["total"]) if pr["total"] else 0,
            "latest_update": {"status": latest.status, "title": latest.title, "by": latest.by_name,
                              "at": latest.created_at.isoformat()} if latest else None}


# ---------- goals ----------

def goal_progress(db: Session, g: Goal) -> int | None:
    if g.metric in ("number", "percent", "currency"):
        span = g.target_value - g.start_value
        if not span:
            return 100 if g.current_value == g.target_value else 0
        return max(0, min(100, round(100 * (g.current_value - g.start_value) / span)))
    if g.metric == "projects":
        ids = list(db.scalars(select(GoalProject.project_id).where(GoalProject.goal_id == g.id)))
        pr = project_progress(db, ids)
        total = sum(pr[i]["total"] for i in ids)
        return round(100 * sum(pr[i]["done"] for i in ids) / total) if total else 0
    return None


def goal_status(g: Goal, progress: int | None, today: date) -> str:
    """Set by hand, or worked out: progress against the time gone since the goal was made, to its due date."""
    if g.status:
        return g.status
    if progress is None or not g.due_date:
        return "on_track"
    if progress >= 100:
        return "complete"
    start = g.created_at.date()
    span = max(1, (g.due_date - start).days)
    expected = max(0, min(100, 100 * (today - start).days / span))
    gap = expected - progress
    return "on_track" if gap <= 10 else "at_risk" if gap <= 25 else "off_track"


def goal_out(db: Session, g: Goal, today: date, with_updates: bool = False) -> dict:
    progress = goal_progress(db, g)
    projects = list(db.scalars(select(Project).join(GoalProject, GoalProject.project_id == Project.id).where(GoalProject.goal_id == g.id)))
    pr = project_progress(db, [p.id for p in projects])
    out = {"id": str(g.id), "title": g.title, "description": g.description, "owner_email": g.owner_email, "period": g.period,
           "due_date": g.due_date.isoformat() if g.due_date else None, "metric": g.metric, "unit": g.unit,
           "start_value": g.start_value, "target_value": g.target_value, "current_value": g.current_value,
           "team_id": str(g.team_id) if g.team_id else None, "parent_id": str(g.parent_id) if g.parent_id else None,
           "progress": progress, "status": goal_status(g, progress, today), "status_set": g.status is not None,
           "projects": [{"id": str(p.id), "name": p.name, "color": p.color, "progress": round(100 * pr[p.id]["done"] / pr[p.id]["total"]) if pr[p.id]["total"] else 0}
                        for p in projects]}
    if with_updates:
        rows = db.scalars(select(GoalUpdate).where(GoalUpdate.goal_id == g.id).order_by(GoalUpdate.created_at))
        out["updates"] = [{"value": u.value, "status": u.status, "note": u.note, "by": u.by_name, "at": u.created_at.isoformat()}
                          for u in rows]
    return out


def parse_day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        raise problem(422, "invalid_date") from None


def week_days(today: date) -> tuple[date, date]:
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def as_utc_day(d: datetime) -> date:
    return d.date()
