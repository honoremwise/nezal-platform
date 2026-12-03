"""Goals: company goals and team goals, sub-goals, progress by a number or by linked projects, and updates."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Goal, GoalProject, GoalUpdate, Team, utcnow
from ..service import clean, get_project, goal_out, me, problem, who
from .api import tenant_db

router = APIRouter(prefix="/api")
Status = Literal["on_track", "at_risk", "off_track", "on_hold", "complete"]


class GoalIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    owner_email: str | None = Field(default=None, max_length=254)
    team_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    period: str = Field(min_length=1, max_length=30)
    due_date: date | None = None
    metric: Literal["none", "number", "percent", "currency", "projects"] = "none"
    unit: str | None = Field(default=None, max_length=20)
    start_value: float = 0
    target_value: float = 100
    current_value: float | None = None
    status: Status | None = None
    project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class UpdateIn(BaseModel):
    value: float | None = None
    status: Status | None = None
    note: str | None = Field(default=None, max_length=1000)


def _goal(db: Session, person: Person, goal_id: uuid.UUID) -> Goal:
    g = db.get(Goal, goal_id)
    if g is None or g.org_id != person.org_id:
        raise problem(404, "not_found")
    return g


def _may_change(person: Person, g: Goal) -> None:
    """The goal's owner, or an administrator."""
    if not person.can_manage and g.owner_email != me(person):
        raise problem(403, "goal_owner_only")


def _save(db: Session, person: Person, g: Goal, data: GoalIn) -> None:
    if data.metric in ("number", "percent", "currency") and data.target_value == data.start_value:
        raise problem(422, "target_equals_start", "target_value")
    if data.team_id is not None:
        t = db.get(Team, data.team_id)
        if t is None or t.org_id != person.org_id:
            raise problem(422, "invalid", "team_id")
    if data.parent_id is not None:
        parent = _goal(db, person, data.parent_id)
        if g.id is not None and (parent.id == g.id or parent.parent_id == g.id):
            raise problem(422, "invalid", "parent_id")
    g.title, g.description, g.period, g.due_date = data.title.strip(), clean(data.description), data.period.strip(), data.due_date
    g.owner_email = (data.owner_email or me(person)).lower()
    g.team_id, g.parent_id, g.metric, g.unit = data.team_id, data.parent_id, data.metric, clean(data.unit)
    g.start_value, g.target_value = data.start_value, data.target_value
    if data.current_value is not None:
        g.current_value = data.current_value
    g.status = data.status
    db.flush()
    wanted = set()
    for pid in data.project_ids:
        p, _ = get_project(db, person, pid)
        wanted.add(p.id)
    old = {r.project_id: r for r in db.scalars(select(GoalProject).where(GoalProject.goal_id == g.id))}
    for pid in wanted - set(old):
        db.add(GoalProject(org_id=g.org_id, goal_id=g.id, project_id=pid))
    for pid, row in old.items():
        if pid not in wanted:
            db.delete(row)


@router.get("/goals")
def list_goals(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    today = utcnow().date()
    rows = db.scalars(select(Goal).where(Goal.org_id == person.org_id).order_by(Goal.created_at)).all()
    return [goal_out(db, g, today) for g in rows]


@router.post("/goals", status_code=201)
def add_goal(data: GoalIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = Goal(org_id=person.org_id, title=data.title, period=data.period, current_value=data.start_value)
    db.add(g)
    _save(db, person, g, data)
    db.commit()
    return goal_out(db, g, utcnow().date(), True)


@router.get("/goals/{goal_id}")
def get_goal(goal_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    today = utcnow().date()
    out = goal_out(db, g, today, True)
    out["children"] = [goal_out(db, c, today) for c in db.scalars(select(Goal).where(Goal.parent_id == g.id).order_by(Goal.created_at))]
    parent = db.get(Goal, g.parent_id) if g.parent_id else None
    out["parent"] = {"id": str(parent.id), "title": parent.title} if parent else None
    return out


@router.put("/goals/{goal_id}")
def edit_goal(goal_id: uuid.UUID, data: GoalIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _may_change(person, g)
    _save(db, person, g, data)
    db.commit()
    return get_goal(goal_id, person, db)


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _may_change(person, g)
    db.delete(g)
    db.commit()


@router.post("/goals/{goal_id}/updates", status_code=201)
def update_goal(goal_id: uuid.UUID, data: UpdateIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A new value (for a goal measured by a number) and/or a status, with a note."""
    g = _goal(db, person, goal_id)
    _may_change(person, g)
    if data.value is not None:
        if g.metric not in ("number", "percent", "currency"):
            raise problem(422, "goal_has_no_number", "value")
        g.current_value = data.value
    if data.status is not None:
        g.status = data.status
    db.add(GoalUpdate(org_id=g.org_id, goal_id=g.id, value=data.value, status=data.status, note=clean(data.note), by_name=who(person)))
    db.commit()
    return get_goal(goal_id, person, db)
