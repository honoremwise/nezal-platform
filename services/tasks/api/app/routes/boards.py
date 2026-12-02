"""Boards: making them, their workflow (columns with sub-columns and WIP limits, swimlanes, card types), their
members, the whole board as the screen draws it, and its analytics."""

import re
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Board, BoardMember, Card, Column, Lane, Person as Member, Workspace, utcnow
from ..service import analytics, burn, card_out, children_progress, clean, column_tree, columns_of, get_board, leaves, new_board, problem
from .api import tenant_db

router = APIRouter(prefix="/api")
COLOR = r"^#[0-9a-fA-F]{6}$"


class BoardIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    kind: Literal["team", "initiatives"] = "team"
    is_private: bool = False


class CardTypeIn(BaseModel):
    key: str | None = Field(default=None, max_length=30)
    name: str = Field(min_length=1, max_length=40)
    color: str = Field(pattern=COLOR)


class BoardEdit(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    wip_policy: Literal["warn", "block"] = "warn"
    is_private: bool = False
    card_types: list[CardTypeIn] = Field(min_length=1, max_length=20)
    is_archived: bool = False


class ColumnIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=60)
    stage: Literal["requested", "in_progress", "done"]
    wip_limit: int | None = Field(default=None, gt=0, le=999)
    description: str | None = Field(default=None, max_length=300)
    children: list["ColumnIn"] = Field(default_factory=list, max_length=8)


ColumnIn.model_rebuild()


class LaneIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=60)
    color: str = Field(default="#338ced", pattern=COLOR)
    wip_limit: int | None = Field(default=None, gt=0, le=999)


class WorkflowIn(BaseModel):
    columns: list[ColumnIn] = Field(min_length=1, max_length=15)
    lanes: list[LaneIn] = Field(min_length=1, max_length=15)


class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str | None = Field(default=None, max_length=160)
    role: Literal["manager", "member", "observer"] = "member"


class MembersIn(BaseModel):
    members: list[MemberIn] = Field(max_length=200)


def board_out(db: Session, board: Board, role: str, with_cards: bool = True) -> dict:
    cols = columns_of(db, board.id)
    lanes = list(db.scalars(select(Lane).where(Lane.board_id == board.id).order_by(Lane.position)))
    cards = list(db.scalars(select(Card).where(Card.board_id == board.id, Card.is_archived.is_(False))
                            .order_by(Card.position))) if with_cards else []
    counts: dict[uuid.UUID, int] = {}
    for c in cards:
        counts[c.column_id] = counts.get(c.column_id, 0) + 1
    progress = children_progress(db, [c.id for c in cards]) if board.kind == "initiatives" else {}
    parent_ids = {c.parent_id for c in cards if c.parent_id}
    parents = {p.id: p for p in db.scalars(select(Card).where(Card.id.in_(parent_ids)))} if parent_ids else {}
    now = utcnow()
    members = db.scalars(select(BoardMember).where(BoardMember.board_id == board.id).order_by(BoardMember.name)).all()
    stages = {c.id: c.stage for c in cols}
    lane_counts = {}
    for c in cards:
        if stages.get(c.column_id) == "in_progress":
            lane_counts[c.lane_id] = lane_counts.get(c.lane_id, 0) + 1
    return {
        "id": str(board.id), "workspace_id": str(board.workspace_id), "name": board.name, "description": board.description,
        "kind": board.kind, "wip_policy": board.wip_policy, "is_private": board.is_private, "card_types": board.card_types, "is_archived": board.is_archived,
        "my_role": role,
        "columns": column_tree(cols, counts),
        "leaf_columns": [str(c.id) for c in leaves(cols)],
        "lanes": [{"id": str(lane.id), "name": lane.name, "color": lane.color, "wip_limit": lane.wip_limit,
                   "in_progress": lane_counts.get(lane.id, 0)} for lane in lanes],
        "members": [{"email": m.email, "name": m.name, "role": m.role} for m in members],
        "cards": [card_out(c, now, progress.get(c.id), parents.get(c.parent_id)) for c in cards],
    }


@router.post("/workspaces/{workspace_id}/boards", status_code=201)
def add_board(workspace_id: uuid.UUID, data: BoardIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Any staff member makes a board; they become its manager."""
    ws = db.get(Workspace, workspace_id)
    if ws is None or ws.org_id != person.org_id:
        raise problem(404, "not_found")
    board = new_board(db, person, ws, data.name.strip(), data.kind, clean(data.description))
    board.is_private = data.is_private
    db.commit()
    return board_out(db, board, "admin" if person.can_manage else "manager")


@router.get("/boards/{board_id}")
def get_one(board_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    board, role = get_board(db, person, board_id)
    return board_out(db, board, role)


@router.patch("/boards/{board_id}")
def edit_board(board_id: uuid.UUID, data: BoardEdit, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    board, role = get_board(db, person, board_id, "manage")
    types, keys = [], set()
    for t in data.card_types:
        key = (t.key or re.sub(r"[^a-z0-9]+", "_", t.name.lower()).strip("_") or "type")[:30]
        while key in keys:
            key = f"{key[:27]}_{len(keys)}"
        keys.add(key)
        types.append({"key": key, "name": t.name.strip(), "color": t.color.lower()})
    used = set(db.scalars(select(Card.type_key).where(Card.board_id == board.id, Card.is_archived.is_(False)).distinct()))
    if used - keys:
        raise problem(409, "card_type_in_use", "card_types")
    board.name, board.description, board.wip_policy = data.name.strip(), clean(data.description), data.wip_policy
    board.card_types, board.is_archived, board.is_private = types, data.is_archived, data.is_private
    db.commit()
    return board_out(db, board, role)


@router.put("/boards/{board_id}/workflow")
def set_workflow(board_id: uuid.UUID, data: WorkflowIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The columns (left to right, with their sub-columns) and lanes (top to bottom). Columns and lanes not sent
    are removed, which is refused while cards are in them; a column that gets sub-columns must be empty."""
    board, role = get_board(db, person, board_id, "manage")
    old_cols = {c.id: c for c in columns_of(db, board.id)}
    old_lanes = {lane.id: lane for lane in db.scalars(select(Lane).where(Lane.board_id == board.id))}
    in_use = dict(db.execute(select(Card.column_id, func.count()).where(Card.board_id == board.id, Card.is_archived.is_(False))
                             .group_by(Card.column_id)).all())
    lane_use = dict(db.execute(select(Card.lane_id, func.count()).where(Card.board_id == board.id, Card.is_archived.is_(False))
                               .group_by(Card.lane_id)).all())
    if not any(c.stage == "done" for c in data.columns) or not any(c.stage != "done" for c in data.columns):
        raise problem(422, "workflow_needs_done", "columns")
    kept: set[uuid.UUID] = set()

    def save(c: ColumnIn, position: int, parent: Column | None) -> None:
        if c.id is not None and c.id in old_cols:
            col = old_cols[c.id]
        elif c.id is not None:
            raise problem(422, "invalid", "columns")
        else:
            col = Column(org_id=board.org_id, board_id=board.id)
            db.add(col)
        col.name, col.stage, col.position, col.wip_limit = c.name.strip(), (parent.stage if parent else c.stage), position, c.wip_limit
        col.description = clean(c.description)
        db.flush()
        col.parent_id = parent.id if parent else None
        kept.add(col.id)
        if c.children:
            if parent is not None:
                raise problem(422, "two_levels_only", "columns")
            if in_use.get(col.id):
                raise problem(409, "column_has_cards", "columns")
            for i, kid in enumerate(c.children):
                save(kid, i, col)

    for i, c in enumerate(data.columns):
        save(c, i, None)
    gone = [c for cid, c in old_cols.items() if cid not in kept]
    if any(in_use.get(c.id) for c in gone):
        raise problem(409, "column_has_cards", "columns")
    if any(db.scalar(select(Card.id).where(Card.column_id == c.id).limit(1)) for c in gone):
        raise problem(409, "column_has_cards", "columns")  # archived cards keep their column
    for c in sorted(gone, key=lambda c: c.parent_id is None):
        db.delete(c)
    lane_kept = set()
    for i, ln in enumerate(data.lanes):
        if ln.id is not None and ln.id in old_lanes:
            lane = old_lanes[ln.id]
        elif ln.id is not None:
            raise problem(422, "invalid", "lanes")
        else:
            lane = Lane(org_id=board.org_id, board_id=board.id)
            db.add(lane)
        lane.name, lane.color, lane.position, lane.wip_limit = ln.name.strip(), ln.color.lower(), i, ln.wip_limit
        db.flush()
        lane_kept.add(lane.id)
    for lid, lane in old_lanes.items():
        if lid not in lane_kept:
            if lane_use.get(lid) or db.scalar(select(Card.id).where(Card.lane_id == lid).limit(1)):
                raise problem(409, "lane_has_cards", "lanes")
            db.delete(lane)
    db.commit()
    return board_out(db, board, role)


@router.put("/boards/{board_id}/members")
def set_members(board_id: uuid.UUID, data: MembersIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Everyone on the board, with their role. At least one manager stays (administrators manage every board anyway)."""
    board, role = get_board(db, person, board_id, "manage")
    names = {m.email: m.name for m in db.scalars(select(Member).where(Member.org_id == person.org_id))}
    seen = {}
    for m in data.members:
        email = m.email.strip().lower()
        if "@" not in email:
            raise problem(422, "invalid_email", "members")
        seen[email] = (clean(m.name) or names.get(email) or email.split("@")[0], m.role)
    if not person.can_manage and not any(r == "manager" for _, r in seen.values()):
        raise problem(422, "board_needs_manager", "members")
    for old in db.scalars(select(BoardMember).where(BoardMember.board_id == board.id)):
        if old.email not in seen:
            db.delete(old)
        else:
            old.name, old.role = seen.pop(old.email)
    for email, (name, r) in seen.items():
        db.add(BoardMember(org_id=board.org_id, board_id=board.id, email=email, name=name[:160], role=r))
    db.commit()
    return board_out(db, board, role, with_cards=False)


@router.get("/boards/{board_id}/analytics")
def board_analytics(board_id: uuid.UUID, days: int = 30, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    board, _ = get_board(db, person, board_id)
    return analytics(db, board, min(max(days, 7), 365), utcnow())


@router.get("/boards/{board_id}/burn")
def board_burn(board_id: uuid.UUID, days: int = 30, target: date | None = None, measure: str = "cards",
               person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Burndown and burn-up of the board: its cards over the last days, towards a target date."""
    board, _ = get_board(db, person, board_id)
    today = utcnow().date()
    cards = list(db.scalars(select(Card).where(Card.board_id == board.id)))
    start = today - timedelta(days=min(max(days, 7), 365) - 1)
    return burn(db, cards, start, target, today, "size" if measure == "size" else "cards")


@router.get("/boards/{board_id}/archive")
def archived_cards(board_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    board, _ = get_board(db, person, board_id)
    now = utcnow()
    rows = db.scalars(select(Card).where(Card.board_id == board.id, Card.is_archived.is_(True))
                      .order_by(Card.updated_at.desc()).limit(200))
    return [card_out(c, now) for c in rows]
