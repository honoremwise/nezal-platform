"""/api: health, who is signed in, the people of the business, workspaces and their portfolio dashboard."""

import uuid
from collections.abc import Iterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..config import get_settings
from ..db import session_for
from ..models import Board, Card, Column, Notice, Objective, Person as Member, Workspace, utcnow
from ..service import children_progress, clean, objective_out, problem, visible_boards  # noqa: F401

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
    unread = db.scalar(select(func.count()).select_from(Notice).where(Notice.email == person.email.lower(),
                                                                      Notice.read_at.is_(None))) or 0
    return {
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug},
        "role": person.role, "is_admin": person.can_manage, "unread": unread, "expires": person.expires,
    }


@router.get("/people")
def people(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Everyone who has opened Tasks in this business: who can be put on boards and cards."""
    rows = db.scalars(select(Member).where(Member.org_id == person.org_id, Member.is_active.is_(True)).order_by(Member.name))
    return [{"email": m.email, "name": m.name} for m in rows]


# ---------- workspaces ----------

class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)


def _workspace(db: Session, person: Person, workspace_id: uuid.UUID) -> Workspace:
    ws = db.get(Workspace, workspace_id)
    if ws is None or ws.org_id != person.org_id:
        raise problem(404, "not_found")
    return ws


@router.get("/workspaces")
def list_workspaces(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Workspaces with the boards this person is on (administrators: all), each with its card counts."""
    boards = visible_boards(db, person)
    ids = [b.id for b in boards]
    counts = {}
    if ids:
        rows = db.execute(select(Card.board_id, Column.stage, func.count()).join(Column, Column.id == Card.column_id)
                          .where(Card.board_id.in_(ids), Card.is_archived.is_(False)).group_by(Card.board_id, Column.stage)).all()
        for board_id, stage, n in rows:
            counts.setdefault(board_id, {"requested": 0, "in_progress": 0, "done": 0})[stage] = n
    spaces = db.scalars(select(Workspace).where(Workspace.org_id == person.org_id).order_by(Workspace.position, Workspace.name)).all()
    out = []
    for ws in spaces:
        mine = [b for b in boards if b.workspace_id == ws.id and not b.is_archived]
        if not mine and not person.can_manage:
            continue
        out.append({"id": str(ws.id), "name": ws.name, "description": ws.description, "boards": [
            {"id": str(b.id), "name": b.name, "kind": b.kind, "description": b.description,
             "counts": counts.get(b.id, {"requested": 0, "in_progress": 0, "done": 0})} for b in mine]})
    return out


@router.post("/workspaces", status_code=201)
def add_workspace(data: WorkspaceIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    position = db.scalar(select(func.count()).select_from(Workspace).where(Workspace.org_id == person.org_id)) or 0
    ws = Workspace(org_id=person.org_id, name=data.name.strip(), description=clean(data.description), position=position)
    db.add(ws)
    db.commit()
    return {"id": str(ws.id), "name": ws.name, "description": ws.description, "boards": []}


@router.patch("/workspaces/{workspace_id}")
def edit_workspace(workspace_id: uuid.UUID, data: WorkspaceIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    ws = _workspace(db, person, workspace_id)
    ws.name, ws.description = data.name.strip(), clean(data.description)
    db.commit()
    return {"id": str(ws.id), "name": ws.name, "description": ws.description}


@router.delete("/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    ws = _workspace(db, person, workspace_id)
    if db.scalar(select(Board.id).where(Board.workspace_id == ws.id).limit(1)):
        raise problem(409, "workspace_has_boards")
    db.delete(ws)
    db.commit()


# ---------- portfolio: the workspace's initiatives at a glance ----------

@router.get("/workspaces/{workspace_id}/portfolio")
def portfolio(workspace_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The initiatives of the workspace (cards on its initiatives boards the person can see): health, progress
    from their children, dates and owner; finished cards per month across its boards; and the OKRs."""
    ws = _workspace(db, person, workspace_id)
    boards = [b for b in visible_boards(db, person) if b.workspace_id == ws.id and not b.is_archived]
    initiative_boards = [b.id for b in boards if b.kind == "initiatives"]
    now = utcnow()
    items = list(db.scalars(select(Card).where(Card.board_id.in_(initiative_boards or [uuid.uuid4()]), Card.is_archived.is_(False))
                            .order_by(Card.due_date.nulls_last(), Card.number)))
    progress = children_progress(db, [c.id for c in items])
    stages = dict(db.execute(select(Column.id, Column.stage).where(Column.board_id.in_([b.id for b in boards] or [uuid.uuid4()]))).all())
    initiatives = []
    for c in items:
        done, total = progress.get(c.id, (0, 0))
        finished = stages.get(c.column_id) == "done"
        pct = 100 if finished else round(100 * done / total) if total else 0
        health = c.health or ("on_track" if finished else "off_track" if c.due_date and c.due_date < now.date() else "on_track")
        initiatives.append({"id": str(c.id), "number": c.number, "title": c.title, "board_id": str(c.board_id),
                            "type_key": c.type_key, "owner_email": c.owner_email or (c.assignees or [None])[0],
                            "start_date": c.start_date.isoformat() if c.start_date else None,
                            "due_date": c.due_date.isoformat() if c.due_date else None, "health": health,
                            "stage": stages.get(c.column_id), "progress": pct, "children_done": done, "children_total": total})
    # Finished cards per month, last 6 months, across the workspace's boards.
    months = []
    y, m = now.year, now.month
    for _ in range(6):
        months.insert(0, (y, m))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    first = datetime(months[0][0], months[0][1], 1, tzinfo=timezone.utc)
    done_rows = db.execute(select(Card.done_at).where(Card.board_id.in_([b.id for b in boards] or [uuid.uuid4()]),
                                                      Card.done_at.is_not(None), Card.done_at >= first)).scalars().all()
    per_month = {f"{yy}-{mm:02d}": 0 for yy, mm in months}
    for d in done_rows:
        key = f"{d.year}-{d.month:02d}"
        if key in per_month:
            per_month[key] += 1
    today = now.date()
    objectives = [objective_out(db, o, today) for o in db.scalars(
        select(Objective).where(Objective.workspace_id == ws.id).order_by(Objective.position, Objective.created_at))]
    counted = [i for i in initiatives if i["stage"] != "done"]
    return {
        "workspace": {"id": str(ws.id), "name": ws.name},
        "initiatives": initiatives,
        "summary": {"total": len(initiatives), "on_track": sum(1 for i in counted if i["health"] == "on_track"),
                    "at_risk": sum(1 for i in counted if i["health"] == "at_risk"),
                    "off_track": sum(1 for i in counted if i["health"] == "off_track"),
                    "on_hold": sum(1 for i in counted if i["health"] == "on_hold"),
                    "done": sum(1 for i in initiatives if i["stage"] == "done"),
                    "progress": round(sum(i["progress"] for i in initiatives) / len(initiatives)) if initiatives else 0},
        "finished_per_month": [{"month": k, "cards": v} for k, v in per_month.items()],
        "objectives": objectives,
    }
