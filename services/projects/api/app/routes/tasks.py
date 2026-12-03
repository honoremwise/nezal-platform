"""Tasks: making and changing them, completing, moving (list, board, My Tasks), subtasks, dependencies, comments,
likes, followers, files; My Tasks and the Home page."""

import re
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import files, notify, richtext
from ..auth import Person, current_person
from ..models import Attachment, Notice, Person as Member, Project, ProjectMember, Section, Story, Task, TaskDependency, utcnow
from ..service import (
    activity,
    counts_of,
    follow,
    get_project,
    get_task,
    me,
    next_position,
    place,
    place_mine,
    problem,
    project_out,
    project_progress,
    story,
    task_out,
    unchanged,
    visible_projects,
    who,
)
from .api import tenant_db

router = APIRouter(prefix="/api")
Priority = Literal["low", "medium", "high"]
Bucket = Literal["recent", "today", "upcoming", "later"]


class TaskIn(BaseModel):
    id: uuid.UUID | None = None  # made on a device offline: sent again, it is recorded once
    name: str = Field(min_length=1, max_length=300)
    project_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    assignee_email: str | None = Field(default=None, max_length=254)
    start_date: date | None = None
    due_date: date | None = None
    priority: Priority | None = None
    description: str | None = Field(default=None, max_length=100_000)
    is_milestone: bool = False
    index: int | None = Field(default=None, ge=0)  # place in its section; empty: at the end
    my_bucket: Bucket | None = None  # made from My Tasks
    files: list[dict] = Field(default_factory=list, max_length=10)


class TaskEdit(BaseModel):
    """Only the fields sent are changed."""
    name: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=100_000)
    assignee_email: str | None = Field(default=None, max_length=254)
    start_date: date | None = None
    due_date: date | None = None
    priority: Priority | None = None
    is_milestone: bool | None = None
    tags: list[str] | None = Field(default=None, max_length=12)
    project_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    was: dict | None = None  # made offline: the fields as the person saw them


class CompleteIn(BaseModel):
    completed: bool = True
    was: dict | None = None


class MoveIn(BaseModel):
    section_id: uuid.UUID | None = None
    index: int | None = Field(default=None, ge=0)


class MyMoveIn(BaseModel):
    bucket: Bucket
    index: int | None = Field(default=None, ge=0)


class FollowIn(BaseModel):
    follow: bool = True


class CommentIn(BaseModel):
    id: uuid.UUID | None = None  # made on a device offline: sent again, it is recorded once
    text: str = Field(min_length=1, max_length=100_000)
    files: list[dict] = Field(default_factory=list, max_length=10)


class DependencyIn(BaseModel):
    blocked_by_id: uuid.UUID


class FilesIn(BaseModel):
    files: list[dict] = Field(min_length=1, max_length=10)


def _email(value: str | None) -> str | None:
    value = (value or "").strip().lower()
    if value and "@" not in value:
        raise problem(422, "invalid_email", "assignee_email")
    return value or None


def _day(d: date | None) -> str:
    return d.strftime("%d %b") if d else "no date"


def _tell_assignee(db: Session, person: Person, t: Task, project: Project | None) -> None:
    if t.assignee_email and t.assignee_email != me(person):
        where = f" in {project.name}" if project else ""
        notify.tell(db, t.org_id, t.assignee_email, f"{who(person)} assigned you {t.name}",
                    f"{who(person)} assigned you the task {t.name}{where}."
                    + (f" Due {_day(t.due_date)}." if t.due_date else "")
                    + f"\n\n{notify.link(person.org_slug, f'/tasks/{t.id}')}", "task_assigned", task_id=t.id,
                    project_id=t.project_id, by=who(person))


def _tell_followers(db: Session, person: Person, t: Task, kind: str, subject: str, text: str, skip: set[str] = frozenset()) -> None:
    for email in set(t.followers or []) - {me(person)} - set(skip):
        notify.tell(db, t.org_id, email, subject, f"{text}\n\n{notify.link(person.org_slug, f'/tasks/{t.id}')}", kind,
                    task_id=t.id, project_id=t.project_id, by=who(person))


def _tell_people(db: Session, person: Person, t: Task, kind: str, subject: str, lines: list[str],
                 skip: set[str] = frozenset()) -> None:
    """The task's people (its assignee and followers) hear what changed, in their Inbox and by email."""
    people = (set(t.followers or []) | ({t.assignee_email} if t.assignee_email else set())) - {me(person)} - set(skip)
    text = "\n".join(lines)
    for email in people:
        notify.tell(db, t.org_id, email, subject, f"{text}\n\n{notify.link(person.org_slug, f'/tasks/{t.id}')}", kind,
                    task_id=t.id, project_id=t.project_id, by=who(person))


def _section_name(db: Session, section_id: uuid.UUID | None) -> str:
    return (db.scalar(select(Section.name).where(Section.id == section_id)) if section_id else None) or "no section"


def _section(db: Session, project_id: uuid.UUID | None, section_id: uuid.UUID | None) -> uuid.UUID | None:
    """The section asked for (it must be the project's), else the project's first section."""
    if project_id is None:
        return None
    if section_id:
        s = db.get(Section, section_id)
        if s is None or s.project_id != project_id:
            raise problem(422, "invalid", "section_id")
        return s.id
    return db.scalar(select(Section.id).where(Section.project_id == project_id).order_by(Section.position).limit(1))


def detail(db: Session, person: Person, t: Task, role: str) -> dict:
    today = utcnow().date()
    project = db.get(Project, t.project_id) if t.project_id else None
    projects = {project.id: project} if project else {}
    subtasks = db.scalars(select(Task).where(Task.parent_id == t.id).order_by(Task.position, Task.created_at)).all()
    counts = counts_of(db, [t.id, *[s.id for s in subtasks]])
    parents = []
    p = db.get(Task, t.parent_id) if t.parent_id else None
    while p is not None and len(parents) < 5:
        parents.insert(0, {"id": str(p.id), "name": p.name})
        p = db.get(Task, p.parent_id) if p.parent_id else None
    blocked_by = db.scalars(select(Task).join(TaskDependency, TaskDependency.blocked_by_id == Task.id).where(TaskDependency.task_id == t.id)).all()
    blocking = db.scalars(select(Task).join(TaskDependency, TaskDependency.task_id == Task.id).where(TaskDependency.blocked_by_id == t.id)).all()
    stories = db.scalars(select(Story).where(Story.task_id == t.id).order_by(Story.created_at)).all()
    files_ = db.execute(select(Attachment.id, Attachment.filename, Attachment.size, Attachment.content_type)
                        .where(Attachment.task_id == t.id).order_by(Attachment.created_at)).all()
    sections = db.scalars(select(Section).where(Section.project_id == t.project_id).order_by(Section.position)).all() if t.project_id else []
    names = {m.email: m.name for m in db.scalars(select(Member).where(Member.org_id == t.org_id))}
    mine = me(person)
    return {**task_out(t, today, counts, projects, mine), "description": richtext.show(t.description), "my_role": role,
            "created_by_name": t.created_by_name, "parents": parents,
            "sections": [{"id": str(s.id), "name": s.name} for s in sections],
            "subtasks": [task_out(s, today, counts, projects, mine) for s in subtasks],
            "blocked_by": [{"id": str(b.id), "name": b.name, "completed": b.completed} for b in blocked_by],
            "blocking": [{"id": str(b.id), "name": b.name, "completed": b.completed} for b in blocking],
            "liked_by": [names.get(e, e) for e in t.likes or []],
            "followers_named": [{"email": e, "name": names.get(e, e.split("@")[0])} for e in t.followers or []],
            "stories": [{"id": str(s.id), "kind": s.kind, "text": richtext.show(s.text) if s.kind == "comment" else s.text,
                         "by": s.by_name, "by_email": s.by_email, "at": s.created_at.isoformat(), "likes": len(s.likes or []),
                         "liked": mine in (s.likes or [])} for s in stories],
            "files": [{"id": str(f.id), "name": f.filename, "size": f.size, "type": f.content_type.split(";")[0]} for f in files_]}


@router.post("/tasks", status_code=201)
def add_task(data: TaskIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    if data.id and (known := db.get(Task, data.id)) is not None:
        t, role = get_task(db, person, known.id)
        return detail(db, person, t, role)
    project = None
    parent = None
    if data.parent_id:
        parent, _ = get_task(db, person, data.parent_id, "edit")
        project_id = parent.project_id
    else:
        project_id = data.project_id
    if project_id:
        project, _ = get_project(db, person, project_id, "edit")
    if data.start_date and data.due_date and data.due_date < data.start_date:
        raise problem(422, "due_before_start", "due_date")
    assignee = _email(data.assignee_email)
    if assignee is None and project is None and parent is None:
        assignee = me(person)  # a private task is mine
    now = utcnow()
    section_id = None if parent else _section(db, project_id, data.section_id)
    t = Task(id=data.id or uuid.uuid4(), org_id=person.org_id, project_id=project_id, section_id=section_id, parent_id=parent.id if parent else None,
             name=data.name.strip(), description=richtext.clean(data.description) if data.description and not richtext.is_empty(data.description) else None,
             assignee_email=assignee, assigned_at=now if assignee else None, start_date=data.start_date, due_date=data.due_date,
             priority=data.priority, completed=False, is_milestone=data.is_milestone, my_bucket=data.my_bucket or "recent",
             my_position=-now.timestamp(), likes=[], followers=[], tags=[], created_by=me(person), created_by_name=who(person),
             position=next_position(db, project_id, section_id) if not parent else now.timestamp())
    follow(t, me(person), assignee)
    db.add(t)
    db.flush()
    if parent is None and project_id and data.index is not None:
        place(db, t, section_id, data.index)
    activity(db, t, person, "created this task")
    if data.files:
        for a in files.claimable(db, data.files, me(person)).values():
            a.task_id = t.id
    _tell_assignee(db, person, t, project)
    db.commit()
    return detail(db, person, t, "editor")


@router.get("/tasks/{task_id}")
def get_one(task_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id)
    return detail(db, person, t, role)


@router.patch("/tasks/{task_id}")
def edit_task(task_id: uuid.UUID, data: TaskEdit, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id, "edit")
    sent = data.model_fields_set - {"was"}
    unchanged(detail(db, person, t, role), data.was, data.model_dump(mode="json", include=sent))
    project = db.get(Project, t.project_id) if t.project_id else None
    changes: list[str] = []
    told: set[str] = set()  # already told in their own words
    old_name = t.name
    if "name" in sent and data.name and data.name.strip() != t.name:
        changes.append(f"Name: {t.name} → {data.name.strip()}")
        t.name = data.name.strip()
    if "description" in sent:
        new_description = richtext.clean(data.description) if data.description and not richtext.is_empty(data.description) else None
        if new_description != t.description:
            changes.append("The description was changed.")
        t.description = new_description
    start = data.start_date if "start_date" in sent else t.start_date
    due = data.due_date if "due_date" in sent else t.due_date
    if start and due and due < start:
        raise problem(422, "due_before_start", "due_date")
    if "due_date" in sent and due != t.due_date:
        activity(db, t, person, f"changed the due date to {_day(due)}" if due else "removed the due date")
        changes.append(f"Due date: {_day(t.due_date)} → {_day(due)}")
    if "start_date" in sent and start != t.start_date:
        changes.append(f"Start date: {_day(t.start_date)} → {_day(start)}")
    t.start_date, t.due_date = start, due
    if "assignee_email" in sent:
        assignee = _email(data.assignee_email)
        if assignee != t.assignee_email:
            before = t.assignee_email
            def name_of(e: str | None) -> str:  # a person's name: as Nezal knows them, else as the project lists them
                if not e:
                    return "nobody"
                return (db.scalar(select(Member.name).where(Member.email == e))
                        or db.scalar(select(ProjectMember.name).where(ProjectMember.project_id == t.project_id,
                                                                      ProjectMember.email == e)) or e)
            changes.append(f"Assignee: {name_of(before)} → {name_of(assignee)}")
            if before and before != me(person):  # the one it was taken from hears too
                notify.tell(db, t.org_id, before, f"{who(person)} gave {t.name} to {name_of(assignee)}",
                            f"{who(person)} gave the task {t.name} to {name_of(assignee)}.\n\n{notify.link(person.org_slug, f'/tasks/{t.id}')}",
                            "task_unassigned", task_id=t.id, project_id=t.project_id, by=who(person))
                told.add(before)
            t.assignee_email, t.assigned_at, t.my_bucket = assignee, (utcnow() if assignee else None), "recent"
            t.my_position = -utcnow().timestamp()
            activity(db, t, person, f"assigned to {db.scalar(select(Member.name).where(Member.email == assignee)) or assignee}"
                     if assignee else "unassigned this task")
            follow(t, assignee)
            _tell_assignee(db, person, t, project)
            if assignee:
                told.add(assignee)
    if "priority" in sent and data.priority != t.priority:
        changes.append(f"Priority: {t.priority or 'none'} → {data.priority or 'none'}")
        t.priority = data.priority
    if "is_milestone" in sent and data.is_milestone is not None and data.is_milestone != t.is_milestone:
        changes.append("It is now a milestone." if data.is_milestone else "It is no longer a milestone.")
        t.is_milestone = data.is_milestone
    if "tags" in sent and data.tags is not None:
        t.tags = list(dict.fromkeys(x.strip()[:30] for x in data.tags if x.strip()))
    if "project_id" in sent and data.project_id != t.project_id and t.parent_id is None:
        if data.project_id:
            target, _ = get_project(db, person, data.project_id, "edit")
            t.project_id = target.id
            t.section_id = _section(db, target.id, data.section_id if "section_id" in sent else None)
            t.position = next_position(db, target.id, t.section_id)
            activity(db, t, person, f"moved this task to {target.name}")
            changes.append(f"Project: {project.name if project else 'none'} → {target.name}")
            for sub in db.scalars(select(Task).where(Task.parent_id == t.id)):
                sub.project_id = target.id
        else:
            t.project_id, t.section_id = None, None
            if not t.assignee_email:
                t.assignee_email = me(person)
            activity(db, t, person, "removed this task from its project")
            changes.append(f"Removed from the project {project.name if project else ''}".strip())
    elif "section_id" in sent and data.section_id != t.section_id and t.project_id:
        target_section = _section(db, t.project_id, data.section_id)
        if target_section != t.section_id:
            changes.append(f"Section: {_section_name(db, t.section_id)} → {_section_name(db, target_section)}")
        place(db, t, target_section, None)
    if changes:
        _tell_people(db, person, t, "task_changed", f"{who(person)} changed {old_name}",
                     [f"{who(person)} changed the task {old_name}:", *changes], skip=told)
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/complete")
def complete(task_id: uuid.UUID, data: CompleteIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id, "edit")
    unchanged(detail(db, person, t, role), data.was, {"completed": data.completed})
    if t.completed != data.completed:
        t.completed = data.completed
        t.completed_at = utcnow() if data.completed else None
        t.completed_by = who(person) if data.completed else None
        activity(db, t, person, "completed this task" if data.completed else "marked this task incomplete")
        if data.completed:
            _tell_people(db, person, t, "task_completed", f"{who(person)} completed {t.name}", [f"{who(person)} completed {t.name}."])
        else:
            _tell_people(db, person, t, "task_reopened", f"{who(person)} reopened {t.name}",
                         [f"{who(person)} marked {t.name} as not done."])
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/move")
def move(task_id: uuid.UUID, data: MoveIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Dragged in the list or on the board: to a section, at a place."""
    t, role = get_task(db, person, task_id, "edit")
    if not t.project_id or t.parent_id:
        raise problem(422, "not_in_a_project")
    section_id = _section(db, t.project_id, data.section_id)
    if section_id != t.section_id:
        name = db.scalar(select(Section.name).where(Section.id == section_id))
        activity(db, t, person, f"moved this task to {name}")
        project = db.get(Project, t.project_id)
        _tell_people(db, person, t, "task_moved", f"{who(person)} moved {t.name} to {name}",
                     [f"{who(person)} moved {t.name} from {_section_name(db, t.section_id)} to {name}"
                      + (f" in {project.name}." if project else ".")])
    place(db, t, section_id, data.index)
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/my-move")
def my_move(task_id: uuid.UUID, data: MyMoveIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Dragged in My Tasks (Recently assigned, Today, Upcoming, Later): only for the task's assignee."""
    t, role = get_task(db, person, task_id)
    if t.assignee_email != me(person):
        raise problem(403, "only_your_tasks")
    place_mine(db, t, me(person), data.bucket, data.index)
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/like")
def like(task_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id, "comment")
    likes = list(t.likes or [])
    if me(person) in likes:
        likes.remove(me(person))
    else:
        likes.append(me(person))
        if t.assignee_email and t.assignee_email != me(person):
            notify.tell(db, t.org_id, t.assignee_email, f"{who(person)} liked {t.name}", f"{who(person)} liked your task {t.name}.",
                        "task_liked", task_id=t.id, project_id=t.project_id, by=who(person))
    t.likes = likes
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/follow")
def follow_task(task_id: uuid.UUID, data: FollowIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id)
    if data.follow:
        follow(t, me(person))
    else:
        t.followers = [e for e in t.followers or [] if e != me(person)]
    db.commit()
    return detail(db, person, t, role)


class FollowerIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.post("/tasks/{task_id}/followers")
def add_follower(task_id: uuid.UUID, data: FollowerIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Someone else made a follower (a collaborator) of the task."""
    t, role = get_task(db, person, task_id, "edit")
    follow(t, _email(data.email))
    db.commit()
    return detail(db, person, t, role)


MENTION = re.compile(r"@([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")


@router.post("/tasks/{task_id}/comments", status_code=201)
def comment(task_id: uuid.UUID, data: CommentIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A comment. @name or @email mentions tell those people and make them followers; the followers hear too."""
    t, role = get_task(db, person, task_id, "comment")
    if data.id and db.get(Story, data.id) is not None:
        return detail(db, person, t, role)
    body = richtext.clean(data.text)
    if richtext.is_empty(body):
        raise problem(422, "text_required", "text")
    story(db, t, "comment", body, me(person), who(person), data.id)
    if data.files:
        for a in files.claimable(db, data.files, me(person)).values():
            a.task_id = t.id
    text = richtext.plain(body)
    people = {m.name.lower(): m.email for m in db.scalars(select(Member).where(Member.org_id == person.org_id))}
    mentioned = {m.group(1).lower() for m in MENTION.finditer(text)}
    mentioned |= {email for name, email in people.items() if f"@{name}" in text.lower()}
    mentioned -= {me(person)}
    link = notify.link(person.org_slug, f"/tasks/{t.id}")
    for email in mentioned:
        notify.tell(db, t.org_id, email, f"{who(person)} mentioned you on {t.name}", f"{who(person)}: {text[:500]}\n\n{link}",
                    "mentioned", task_id=t.id, project_id=t.project_id, by=who(person))
    _tell_followers(db, person, t, "commented", f"{who(person)} commented on {t.name}", f"{who(person)}: {text[:500]}", skip=mentioned)
    follow(t, me(person), *mentioned)
    db.commit()
    return detail(db, person, t, role)


@router.post("/stories/{story_id}/like")
def like_story(story_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    s = db.get(Story, story_id)
    if s is None or s.org_id != person.org_id or s.kind != "comment":
        raise problem(404, "not_found")
    t, role = get_task(db, person, s.task_id, "comment")
    likes = list(s.likes or [])
    if me(person) in likes:
        likes.remove(me(person))
    else:
        likes.append(me(person))
    s.likes = likes
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/dependencies")
def add_dependency(task_id: uuid.UUID, data: DependencyIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """This task waits for another (of a project the person can see). No task waits for itself, nor in a circle."""
    t, role = get_task(db, person, task_id, "edit")
    other, _ = get_task(db, person, data.blocked_by_id)
    if other.id == t.id:
        raise problem(422, "invalid", "blocked_by_id")
    # Walk what other waits for: if it reaches t, this would make a circle.
    seen, todo = set(), [other.id]
    while todo:
        cur = todo.pop()
        if cur == t.id:
            raise problem(422, "dependency_circle", "blocked_by_id")
        if cur in seen:
            continue
        seen.add(cur)
        todo.extend(db.scalars(select(TaskDependency.blocked_by_id).where(TaskDependency.task_id == cur)))
    if not db.scalar(select(TaskDependency.id).where(TaskDependency.task_id == t.id, TaskDependency.blocked_by_id == other.id)):
        db.add(TaskDependency(org_id=t.org_id, task_id=t.id, blocked_by_id=other.id))
        activity(db, t, person, f"marked this task as waiting on {other.name}")
    db.commit()
    return detail(db, person, t, role)


@router.delete("/tasks/{task_id}/dependencies/{other_id}")
def remove_dependency(task_id: uuid.UUID, other_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id, "edit")
    for d in db.scalars(select(TaskDependency).where(TaskDependency.task_id == t.id, TaskDependency.blocked_by_id == other_id)):
        db.delete(d)
    db.commit()
    return detail(db, person, t, role)


@router.post("/tasks/{task_id}/files")
def add_files(task_id: uuid.UUID, data: FilesIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, role = get_task(db, person, task_id, "comment")
    for a in files.claimable(db, data.files, me(person)).values():
        a.task_id = t.id
    activity(db, t, person, "attached a file")
    db.commit()
    return detail(db, person, t, role)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t, _ = get_task(db, person, task_id, "edit")
    _tell_people(db, person, t, "task_deleted", f"{who(person)} deleted {t.name}", [f"{who(person)} deleted the task {t.name}."])
    db.flush()
    for n in db.scalars(select(Notice).where(Notice.task_id == t.id, Notice.kind == "task_deleted")):
        n.task_id = None  # the notice stays after the task is gone
    db.delete(t)
    db.commit()


# ---------- My Tasks and Home ----------

@router.get("/my-tasks")
def my_tasks(completed: bool = False, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Tasks given to me, in my buckets and in my order; completed=true: those I finished (the last 100)."""
    projects = {p.id: p for p in visible_projects(db, person)}
    q = select(Task).where(Task.org_id == person.org_id, Task.assignee_email == me(person), Task.completed.is_(completed),
                           or_(Task.project_id.is_(None), Task.project_id.in_(list(projects) or [uuid.uuid4()])))
    q = q.order_by(Task.completed_at.desc()).limit(100) if completed else q.order_by(Task.my_position)
    rows = db.scalars(q).all()
    counts = counts_of(db, [t.id for t in rows])
    today = utcnow().date()
    return [task_out(t, today, counts, projects, me(person)) for t in rows]


@router.get("/home")
def home(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The Home page: my upcoming, overdue and recently completed tasks, my projects, and this week's numbers."""
    today = utcnow().date()
    projects = {p.id: p for p in visible_projects(db, person)}
    mine = select(Task).where(Task.org_id == person.org_id, Task.assignee_email == me(person),
                              or_(Task.project_id.is_(None), Task.project_id.in_(list(projects) or [uuid.uuid4()])))
    open_ = db.scalars(mine.where(Task.completed.is_(False))).all()
    done = db.scalars(mine.where(Task.completed.is_(True)).order_by(Task.completed_at.desc()).limit(20)).all()
    counts = counts_of(db, [t.id for t in [*open_, *done]])
    upcoming = sorted([t for t in open_ if not t.due_date or t.due_date >= today], key=lambda t: (t.due_date or date.max, t.my_position))
    overdue = sorted([t for t in open_ if t.due_date and t.due_date < today], key=lambda t: t.due_date)
    week_start = today - timedelta(days=today.weekday())
    done_week = sum(1 for t in done if t.completed_at and t.completed_at.date() >= week_start)
    recent = sorted(projects.values(), key=lambda p: (p.owner_email != me(person), -p.updated_at.timestamp()))[:8]
    progress = project_progress(db, [p.id for p in recent])

    def out(rows: list[Task]) -> list[dict]:
        return [task_out(t, today, counts, projects, me(person)) for t in rows]

    return {"upcoming": out(upcoming[:30]), "overdue": out(overdue[:30]), "completed": out(done[:20]),
            "projects": [project_out(db, p, progress) for p in recent],
            "stats": {"done_this_week": done_week, "open": len(open_), "overdue": len(overdue)}}
