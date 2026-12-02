"""OKRs and KPIs of a workspace: objectives for a period, their key results (start, target, current value), and
check-ins that draw each key result's trend. Cards can be linked to a key result (the work behind it)."""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Board, BoardMember, Checkin, KeyResult, Objective, Workspace, utcnow
from ..service import clean, objective_out, problem, who
from .api import tenant_db

router = APIRouter(prefix="/api")
Health = Literal["on_track", "at_risk", "off_track", "on_hold"]


class KeyResultIn(BaseModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=200)
    unit: str | None = Field(default=None, max_length=20)
    start_value: float = 0
    target_value: float
    current_value: float | None = None  # empty: the start value
    owner_email: str | None = Field(default=None, max_length=254)
    health: Health | None = None


class ObjectiveIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    owner_email: str | None = Field(default=None, max_length=254)
    period: str = Field(min_length=1, max_length=30)
    start_date: date
    end_date: date
    key_results: list[KeyResultIn] = Field(default_factory=list, max_length=10)


class CheckinIn(BaseModel):
    value: float
    note: str | None = Field(default=None, max_length=500)
    health: Health | None = None


def _workspace(db: Session, person: Person, workspace_id: uuid.UUID) -> Workspace:
    ws = db.get(Workspace, workspace_id)
    if ws is None or ws.org_id != person.org_id:
        raise problem(404, "not_found")
    return ws


def _may_edit(db: Session, person: Person, ws: Workspace) -> None:
    """Administrators, and managers of a board of the workspace."""
    if person.can_manage:
        return
    if not db.scalar(select(BoardMember.id).join(Board, Board.id == BoardMember.board_id).where(
            Board.workspace_id == ws.id, BoardMember.email == person.email.lower(), BoardMember.role == "manager").limit(1)):
        raise problem(403, "board_managers_only")


def _objective(db: Session, person: Person, objective_id: uuid.UUID) -> tuple[Objective, Workspace]:
    o = db.get(Objective, objective_id)
    if o is None or o.org_id != person.org_id:
        raise problem(404, "not_found")
    return o, db.get(Workspace, o.workspace_id)


def _save(db: Session, o: Objective, data: ObjectiveIn) -> None:
    if data.end_date <= data.start_date:
        raise problem(422, "end_before_start", "end_date")
    o.title, o.description, o.period = data.title.strip(), clean(data.description), data.period.strip()
    o.owner_email = clean(data.owner_email.lower() if data.owner_email else None)
    o.start_date, o.end_date = data.start_date, data.end_date
    db.flush()
    old = {k.id: k for k in db.scalars(select(KeyResult).where(KeyResult.objective_id == o.id))}
    kept = set()
    for i, k in enumerate(data.key_results):
        if k.target_value == k.start_value:
            raise problem(422, "target_equals_start", f"key_results.{i}")
        kr = old.get(k.id) if k.id else None
        if k.id and kr is None:
            raise problem(422, "invalid", f"key_results.{i}")
        if kr is None:
            kr = KeyResult(org_id=o.org_id, objective_id=o.id, current_value=k.start_value if k.current_value is None else k.current_value)
            db.add(kr)
        elif k.current_value is not None:
            kr.current_value = k.current_value
        kr.title, kr.unit, kr.start_value, kr.target_value = k.title.strip(), clean(k.unit), k.start_value, k.target_value
        kr.owner_email = clean(k.owner_email.lower() if k.owner_email else None)
        kr.health, kr.position = k.health, i
        db.flush()
        kept.add(kr.id)
    for kid, kr in old.items():
        if kid not in kept:
            db.delete(kr)


@router.get("/workspaces/{workspace_id}/objectives")
def list_objectives(workspace_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    ws = _workspace(db, person, workspace_id)
    today = utcnow().date()
    return [objective_out(db, o, today) for o in db.scalars(
        select(Objective).where(Objective.workspace_id == ws.id).order_by(Objective.position, Objective.created_at))]


@router.post("/workspaces/{workspace_id}/objectives", status_code=201)
def add_objective(workspace_id: uuid.UUID, data: ObjectiveIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    ws = _workspace(db, person, workspace_id)
    _may_edit(db, person, ws)
    position = db.scalar(select(func.count()).select_from(Objective).where(Objective.workspace_id == ws.id)) or 0
    o = Objective(org_id=person.org_id, workspace_id=ws.id, position=position, title=data.title, period=data.period,
                  start_date=data.start_date, end_date=data.end_date)
    db.add(o)
    _save(db, o, data)
    db.commit()
    return objective_out(db, o, utcnow().date())


@router.put("/objectives/{objective_id}")
def edit_objective(objective_id: uuid.UUID, data: ObjectiveIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    o, ws = _objective(db, person, objective_id)
    _may_edit(db, person, ws)
    _save(db, o, data)
    db.commit()
    return objective_out(db, o, utcnow().date())


@router.delete("/objectives/{objective_id}", status_code=204)
def delete_objective(objective_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    o, ws = _objective(db, person, objective_id)
    _may_edit(db, person, ws)
    db.delete(o)
    db.commit()


@router.post("/key-results/{kr_id}/checkins", status_code=201)
def check_in(kr_id: uuid.UUID, data: CheckinIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A new value for the key result (its owner, the objective's owner, or someone who may edit the OKRs)."""
    kr = db.get(KeyResult, kr_id)
    if kr is None or kr.org_id != person.org_id:
        raise problem(404, "not_found")
    o, ws = _objective(db, person, kr.objective_id)
    me = person.email.lower()
    if me not in (kr.owner_email, o.owner_email):
        _may_edit(db, person, ws)
    kr.current_value = data.value
    if data.health is not None:
        kr.health = data.health
    db.add(Checkin(org_id=kr.org_id, key_result_id=kr.id, value=data.value, note=clean(data.note), by_name=who(person)))
    db.commit()
    return objective_out(db, o, utcnow().date())
