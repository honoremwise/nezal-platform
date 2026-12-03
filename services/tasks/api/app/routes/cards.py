"""Cards: making, editing, moving (with WIP limits), blocking, archiving, comments with @mentions, files,
their history, and "my cards" across boards."""

import re
import secrets
import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import files, notify, richtext
from ..auth import Person, current_person
from ..models import (
    Attachment,
    Board,
    BoardMember,
    Card,
    CardEvent,
    Column,
    Comment,
    KeyResult,
    Lane,
    Objective,
    Person as Member,
    utcnow,
)
from ..service import (
    burn,
    card_out,
    children_progress,
    clean,
    columns_of,
    enter,
    event,
    get_board,
    leaves,
    next_number,
    place,
    problem,
    visible_boards,
    who,
    wip_check,
    three_way,
)
from .api import tenant_db

router = APIRouter(prefix="/api")
PRIORITY = r"^(low|normal|high|critical)$"
HEALTH = r"^(on_track|at_risk|off_track|on_hold)$"


class ChecklistItem(BaseModel):
    id: str | None = Field(default=None, max_length=40)
    text: str = Field(min_length=1, max_length=200)
    done: bool = False


class CardIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=100_000)
    type_key: str | None = Field(default=None, max_length=30)
    priority: str = Field(default="normal", pattern=PRIORITY)
    assignees: list[str] = Field(default_factory=list, max_length=10)
    owner_email: str | None = Field(default=None, max_length=254)
    tags: list[str] = Field(default_factory=list, max_length=12)
    size: int | None = Field(default=None, ge=0, le=10_000)
    start_date: date | None = None
    due_date: date | None = None
    checklist: list[ChecklistItem] = Field(default_factory=list, max_length=60)
    parent_id: uuid.UUID | None = None
    health: str | None = Field(default=None, pattern=HEALTH)
    key_result_id: uuid.UUID | None = None
    was: dict | None = None  # changed offline: the fields as the person saw them


class NewCardIn(CardIn):
    id: uuid.UUID | None = None  # made on a device offline: sent again, it is recorded once
    column_id: uuid.UUID | None = None  # default: the first column
    lane_id: uuid.UUID | None = None  # default: the first lane
    files: list[dict] = Field(default_factory=list, max_length=10)


class MoveIn(BaseModel):
    column_id: uuid.UUID
    lane_id: uuid.UUID
    index: int | None = Field(default=None, ge=0)  # place in the cell; empty: at the bottom
    board_id: uuid.UUID | None = None  # another board of the same workspace
    was: dict | None = None  # moved offline: column_id and lane_id as the person saw them


class BlockIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)  # empty: unblock


class CommentIn(BaseModel):
    id: uuid.UUID | None = None  # made on a device offline: sent again, it is recorded once
    body: str = Field(min_length=1, max_length=100_000)
    files: list[dict] = Field(default_factory=list, max_length=10)


class FilesIn(BaseModel):
    files: list[dict] = Field(min_length=1, max_length=10)


def _card(db: Session, person: Person, card_id: uuid.UUID, need: str = "read") -> tuple[Card, Board, str]:
    card = db.get(Card, card_id)
    if card is None or card.org_id != person.org_id:
        raise problem(404, "not_found")
    board, role = get_board(db, person, card.board_id, need)
    return card, board, role


def _emails(values: list[str]) -> list[str]:
    out = []
    for v in values:
        v = v.strip().lower()
        if "@" not in v:
            raise problem(422, "invalid_email", "assignees")
        if v not in out:
            out.append(v)
    return out


def _apply(db: Session, person: Person, board: Board, card: Card, data: CardIn) -> list[str]:
    """Copy the fields; the new assignees, to tell them."""
    types = {t["key"] for t in board.card_types or []}
    type_key = data.type_key or card.type_key or (board.card_types[0]["key"] if board.card_types else "task")
    if type_key not in types:
        raise problem(422, "unknown_card_type", "type_key")
    if data.start_date and data.due_date and data.due_date < data.start_date:
        raise problem(422, "due_before_start", "due_date")
    parent = None
    if data.parent_id:
        parent = db.get(Card, data.parent_id)
        parent_board = db.get(Board, parent.board_id) if parent is not None and parent.org_id == person.org_id else None
        if parent is None or parent.id == card.id or parent_board is None or parent_board.workspace_id != board.workspace_id:
            raise problem(422, "invalid_parent", "parent_id")
        if card.id is not None and parent.parent_id == card.id:
            raise problem(422, "invalid_parent", "parent_id")  # no loops
    if data.key_result_id:
        kr = db.get(KeyResult, data.key_result_id)
        objective = db.get(Objective, kr.objective_id) if kr is not None and kr.org_id == person.org_id else None
        if objective is None or objective.workspace_id != board.workspace_id:
            raise problem(422, "invalid", "key_result_id")
    before = set(card.assignees or [])
    card.title = data.title.strip()
    card.description = richtext.clean(data.description) if data.description and not richtext.is_empty(data.description) else None
    card.type_key, card.priority = type_key, data.priority
    card.assignees = _emails(data.assignees)
    card.owner_email = clean(data.owner_email.lower() if data.owner_email else None)
    card.tags = list(dict.fromkeys(t.strip()[:30] for t in data.tags if t.strip()))
    card.size, card.start_date, card.due_date = data.size, data.start_date, data.due_date
    card.checklist = [{"id": i.id or secrets.token_hex(4), "text": i.text.strip(), "done": i.done} for i in data.checklist]
    card.parent_id = parent.id if parent else None
    card.health = data.health
    card.key_result_id = data.key_result_id
    return [e for e in card.assignees if e not in before and e != person.email.lower()]


def _tell_assigned(db: Session, person: Person, card: Card, emails: list[str]) -> None:
    for email in emails:
        notify.tell(db, card, email, f"[#{card.number}] {card.title}",
                    f"{who(person)} gave you card #{card.number}: {card.title}\n\n{notify.link(person.org_slug, f'/cards/{card.id}')}",
                    "card_assigned", f"assigned:{card.id}:{email}:{utcnow().timestamp():.0f}")


def _tell_people(db: Session, person: Person, card: Card, kind: str, subject: str, lines: list[str],
                 skip: set[str] = frozenset()) -> None:
    """The people on the card and its owner hear about a change, except whoever made it."""
    people = set(card.assignees or []) | ({card.owner_email} if card.owner_email else set())
    link = notify.link(person.org_slug, f"/cards/{card.id}")
    for email in sorted(people - {person.email.lower()} - set(skip)):
        notify.tell(db, card, email, f"[#{card.number}] {subject}", "\n".join(lines) + f"\n\n{link}", kind,
                    f"{kind}:{card.id}:{email}:{uuid.uuid4().hex[:12]}")


def _day(d: date | None) -> str:
    return d.strftime("%d %b %Y") if d else "none"


def full(db: Session, card: Card, board: Board, role: str) -> dict:
    now = utcnow()
    progress = children_progress(db, [card.id])
    parent = db.get(Card, card.parent_id) if card.parent_id else None
    out = card_out(card, now, progress.get(card.id), parent)
    children = db.scalars(select(Card).where(Card.parent_id == card.id, Card.is_archived.is_(False)).order_by(Card.number)).all()
    stages = dict(db.execute(select(Column.id, Column.stage).where(Column.id.in_([c.column_id for c in children] or [uuid.uuid4()]))).all())
    boards = {b.id: b.name for b in db.scalars(select(Board).where(Board.id.in_({c.board_id for c in children} or {uuid.uuid4()})))}
    columns = {c.id: c.name for c in columns_of(db, board.id)}
    events = db.scalars(select(CardEvent).where(CardEvent.card_id == card.id).order_by(CardEvent.at.desc()).limit(100)).all()
    comments = db.scalars(select(Comment).where(Comment.card_id == card.id).order_by(Comment.created_at)).all()
    files_ = db.execute(select(Attachment.id, Attachment.filename, Attachment.size, Attachment.content_type, Attachment.uploaded_by)
                        .where(Attachment.card_id == card.id).order_by(Attachment.created_at)).all()
    return {**out, "description": richtext.show(card.description), "checklist": card.checklist or [],
            "board": {"id": str(board.id), "name": board.name, "kind": board.kind, "workspace_id": str(board.workspace_id),
                      "card_types": board.card_types},
            "my_role": role,
            "children": [{"id": str(c.id), "number": c.number, "title": c.title, "board": boards.get(c.board_id),
                          "stage": stages.get(c.column_id), "assignees": c.assignees or []} for c in children],
            "events": [{"kind": e.kind, "by": e.by_name, "at": e.at.isoformat(), "data": e.data,
                        "from": columns.get(e.from_column_id) if e.from_column_id else None,
                        "to": columns.get(e.to_column_id) if e.to_column_id else None} for e in events],
            "comments": [{"id": str(m.id), "author": m.author_name, "author_email": m.author_email,
                          "body": richtext.show(m.body), "at": m.created_at.isoformat()} for m in comments],
            "files": [{"id": str(f.id), "name": f.filename, "size": f.size, "type": f.content_type.split(";")[0]} for f in files_]}


def _join_files(db: Session, person: Person, card: Card, refs: list[dict]) -> None:
    for a in files.claimable(db, refs, person.email.lower()).values():
        a.card_id = card.id


@router.post("/boards/{board_id}/cards", status_code=201)
def add_card(board_id: uuid.UUID, data: NewCardIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    board, role = get_board(db, person, board_id, "work")
    if data.id and (known := db.get(Card, data.id)) is not None and known.org_id == person.org_id:
        return {**full(db, known, *_card(db, person, known.id)[1:]), "wip_over": []}
    cols = columns_of(db, board.id)
    leaf = leaves(cols)
    column = next((c for c in leaf if c.id == data.column_id), None) if data.column_id else leaf[0]
    lane_q = select(Lane).where(Lane.board_id == board.id).order_by(Lane.position)
    lanes = list(db.scalars(lane_q))
    lane = next((x for x in lanes if x.id == data.lane_id), None) if data.lane_id else lanes[0]
    if column is None or lane is None:
        raise problem(422, "invalid_place", "column_id")
    over = wip_check(db, board, column, lane, None)
    now = utcnow()
    card = Card(id=data.id or uuid.uuid4(), org_id=person.org_id, number=next_number(db, person.org_id), board_id=board.id, lane_id=lane.id,
                created_by=who(person), created_at=now, assignees=[], tags=[], checklist=[], is_archived=False, title=data.title)
    enter(card, column, now)
    new = _apply(db, person, board, card, data)
    db.add(card)
    db.flush()
    place(db, card, column, lane, 0 if column.stage == "requested" else None)
    event(db, card, "created", who(person), {"wip_over": over} if over else {}, to_col=column.id, at=now)
    if data.files:
        _join_files(db, person, card, data.files)
    _tell_assigned(db, person, card, new)
    db.commit()
    return {**full(db, card, board, role), "wip_over": over}


@router.get("/cards/{card_id}")
def get_card(card_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    card, board, role = _card(db, person, card_id)
    return full(db, card, board, role)


@router.put("/cards/{card_id}")
def edit_card(card_id: uuid.UUID, data: CardIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    card, board, role = _card(db, person, card_id, "work")
    if data.was:
        data = CardIn.model_validate(three_way(full(db, card, board, role), data.was, data.model_dump(mode="json", exclude={"was"})))
    before = {"title": card.title, "due_date": card.due_date, "priority": card.priority, "assignees": list(card.assignees or []),
              "description": card.description}
    new = _apply(db, person, board, card, data)
    changed = [k for k, v in before.items() if v != getattr(card, k)]
    if changed:
        event(db, card, "edited", who(person), {"fields": changed})
    _tell_assigned(db, person, card, new)
    lines = []
    if "title" in changed:
        lines.append(f"Title: {before['title']} → {card.title}")
    if "due_date" in changed:
        lines.append(f"Due date: {_day(before['due_date'])} → {_day(card.due_date)}")
    if "priority" in changed:
        lines.append(f"Priority: {before['priority']} → {card.priority}")
    if "description" in changed:
        lines.append("The description was changed.")
    if lines:
        _tell_people(db, person, card, "card_changed", f"{who(person)} changed {card.title}",
                     [f"{who(person)} changed card #{card.number} {card.title}:", *lines], skip=set(new))
    db.commit()
    return full(db, card, board, role)


@router.post("/cards/{card_id}/move")
def move_card(card_id: uuid.UUID, data: MoveIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Drag and drop: to a column and lane (of this board, or another board of the same workspace), at a place.
    Goes over a WIP limit with a warning, or is refused when the board blocks."""
    card, board, role = _card(db, person, card_id, "work")
    if data.was:
        names = {str(c.id): c.name for c in columns_of(db, board.id)}
        names |= {str(x.id): x.name for x in db.scalars(select(Lane).where(Lane.board_id == board.id))}
        three_way({"column_id": str(card.column_id), "lane_id": str(card.lane_id)}, data.was,
                  {"column_id": str(data.column_id), "lane_id": str(data.lane_id)}, names)
    target = board
    if data.board_id and data.board_id != board.id:
        target, _ = get_board(db, person, data.board_id, "work")
        if target.workspace_id != board.workspace_id:
            raise problem(422, "other_workspace", "board_id")
    column = next((c for c in leaves(columns_of(db, target.id)) if c.id == data.column_id), None)
    lane = db.get(Lane, data.lane_id)
    if column is None or lane is None or lane.board_id != target.id:
        raise problem(422, "invalid_place", "column_id")
    if target.id != board.id and card.type_key not in {t["key"] for t in target.card_types}:
        card.type_key = target.card_types[0]["key"]
    same_column = card.column_id == column.id and card.board_id == target.id
    over = [] if same_column and card.lane_id == lane.id else wip_check(db, target, column, lane, card)
    from_col, from_lane = card.column_id, card.lane_id
    now = utcnow()
    card.board_id, card.lane_id = target.id, lane.id
    if not same_column:
        enter(card, column, now)
        event(db, card, "moved", who(person), {"wip_over": over, **({"from_board": board.name} if target.id != board.id else {})},
              from_col=from_col, to_col=column.id, at=now)
    place(db, card, column, lane, data.index)
    if not same_column or from_lane != lane.id:
        names = {c.id: c.name for c in columns_of(db, board.id)} | {c.id: c.name for c in columns_of(db, target.id)}
        old_lane = db.get(Lane, from_lane)
        where = []
        if not same_column:
            where.append(f"from {names.get(from_col, '?')} to {column.name}" + (f" on {target.name}" if target.id != board.id else ""))
        if from_lane != lane.id:
            where.append(f"from the {old_lane.name if old_lane else '?'} lane to {lane.name}")
        _tell_people(db, person, card, "card_moved", f"{who(person)} moved {card.title} to {column.name}",
                     [f"{who(person)} moved card #{card.number} {card.title} " + " and ".join(where) + "."])
    db.commit()
    return {"card": full(db, card, target, role), "wip_over": over}


@router.post("/cards/{card_id}/block")
def block_card(card_id: uuid.UUID, data: BlockIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    card, board, role = _card(db, person, card_id, "work")
    reason = clean(data.reason)
    if bool(reason) != bool(card.blocked_reason) or reason != card.blocked_reason:
        event(db, card, "blocked" if reason else "unblocked", who(person), {"reason": reason} if reason else {})
    card.blocked_reason = reason
    if reason:
        for email in set(card.assignees or []) - {person.email.lower()}:
            notify.tell(db, card, email, f"[#{card.number}] Blocked: {card.title}",
                        f"{who(person)} marked card #{card.number} blocked: {reason}\n\n{notify.link(person.org_slug, f'/cards/{card.id}')}",
                        "card_blocked", f"blocked:{card.id}:{email}:{utcnow().timestamp():.0f}")
    db.commit()
    return full(db, card, board, role)


@router.post("/cards/{card_id}/archive")
def archive_card(card_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    card, board, role = _card(db, person, card_id, "work")
    if not card.is_archived:
        card.is_archived = True
        event(db, card, "archived", who(person))
        _tell_people(db, person, card, "card_archived", f"{who(person)} archived {card.title}",
                     [f"{who(person)} archived card #{card.number} {card.title}."])
        db.commit()
    return full(db, card, board, role)


@router.post("/cards/{card_id}/restore")
def restore_card(card_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    card, board, role = _card(db, person, card_id, "work")
    if card.is_archived:
        card.is_archived = False
        event(db, card, "restored", who(person), to_col=card.column_id)
        column, lane = db.get(Column, card.column_id), db.get(Lane, card.lane_id)
        place(db, card, column, lane, None)
        db.commit()
    return full(db, card, board, role)


MENTION = re.compile(r"@([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})|data-mention=\"([^\"]+)\"")


@router.post("/cards/{card_id}/comments", status_code=201)
def add_comment(card_id: uuid.UUID, data: CommentIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A comment. @name or @email mentions tell those people; the card's people hear about it too."""
    card, board, role = _card(db, person, card_id, "work")
    if data.id and db.get(Comment, data.id) is not None:
        return full(db, card, board, role)
    body = richtext.clean(data.body)
    if richtext.is_empty(body):
        raise problem(422, "body_required", "body")
    db.add(Comment(id=data.id or uuid.uuid4(), org_id=card.org_id, card_id=card.id, author_email=person.email.lower(), author_name=who(person), body=body))
    if data.files:
        _join_files(db, person, card, data.files)
    text = richtext.plain(body)
    people = {m.name.lower(): m.email for m in db.scalars(select(Member).where(Member.org_id == person.org_id))}
    mentioned = {m.group(1).lower() for m in MENTION.finditer(data.body) if m.group(1)}
    mentioned |= {people[n] for n in people if f"@{n}" in text.lower()}
    stamp = f"{utcnow().timestamp():.0f}"
    link = notify.link(person.org_slug, f"/cards/{card.id}")
    for email in mentioned - {person.email.lower()}:
        notify.tell(db, card, email, f"[#{card.number}] {who(person)} mentioned you",
                    f"{who(person)} on card #{card.number} {card.title}:\n{text[:500]}\n\n{link}", "mentioned",
                    f"mention:{card.id}:{email}:{stamp}")
    for email in (set(card.assignees or []) | ({card.owner_email} if card.owner_email else set())) - mentioned - {person.email.lower()}:
        notify.tell(db, card, email, f"[#{card.number}] New comment: {card.title}",
                    f"{who(person)}:\n{text[:500]}\n\n{link}", "comment", f"comment:{card.id}:{email}:{stamp}")
    db.commit()
    return full(db, card, board, role)


@router.post("/cards/{card_id}/files")
def add_files(card_id: uuid.UUID, data: FilesIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    card, board, role = _card(db, person, card_id, "work")
    _join_files(db, person, card, data.files)
    db.commit()
    return full(db, card, board, role)


@router.get("/cards/{card_id}/burn")
def initiative_burn(card_id: uuid.UUID, measure: str = "cards", person: Person = Depends(current_person),
                    db: Session = Depends(tenant_db)):
    """Burndown and burn-up of an initiative: the cards that belong to it, from its start (or its first card) to
    its due date."""
    card, _, _ = _card(db, person, card_id)
    children = list(db.scalars(select(Card).where(Card.parent_id == card.id)))
    today = utcnow().date()
    first = min([c.created_at.date() for c in children] + [card.created_at.date()])
    start = min(card.start_date or first, first, today)
    if (today - start).days > 365:
        start = today - timedelta(days=365)
    return burn(db, children, start, card.due_date, today, "size" if measure == "size" else "cards")


@router.get("/my/cards")
def my_cards(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Cards given to me (or that I own) on boards I am on, not finished, soonest due first."""
    boards = {b.id: b for b in visible_boards(db, person)}
    if not boards:
        return []
    me = person.email.lower()
    done = [c.id for c in db.scalars(select(Column).where(Column.board_id.in_(boards), Column.stage == "done"))]
    rows = db.scalars(select(Card).where(Card.board_id.in_(boards), Card.is_archived.is_(False),
                                         Card.column_id.not_in(done or [uuid.uuid4()]),
                                         or_(Card.assignees.contains([me]), Card.owner_email == me))
                      .order_by(Card.due_date.nulls_last(), Card.number)).all()
    names = {c.id: c.name for c in db.scalars(select(Column).where(Column.id.in_({c.column_id for c in rows} or {uuid.uuid4()})))}
    now = utcnow()
    return [{**card_out(c, now), "board": boards[c.board_id].name, "column": names.get(c.column_id)} for c in rows]


@router.get("/search")
def search(q: str, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Cards by number (#12) or words in the title, on boards I am on."""
    boards = {b.id: b for b in visible_boards(db, person)}
    q = q.strip()
    if not boards or len(q) < 1:
        return []
    query = select(Card).where(Card.board_id.in_(boards))
    number = q.lstrip("#")
    query = query.where(Card.number == int(number)) if number.isdigit() else query.where(Card.title.ilike(f"%{q[:80]}%"))
    now = utcnow()
    return [{**card_out(c, now), "board": boards[c.board_id].name} for c in db.scalars(query.order_by(Card.number.desc()).limit(20))]


@router.get("/boards/{board_id}/parents")
def parent_choices(board_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Cards a card of this board can belong to: those on the initiatives boards of its workspace."""
    board, _ = get_board(db, person, board_id)
    initiative_boards = [b.id for b in db.scalars(select(Board).where(Board.workspace_id == board.workspace_id,
                                                                      Board.kind == "initiatives", Board.is_archived.is_(False)))]
    rows = db.scalars(select(Card).where(Card.board_id.in_(initiative_boards or [uuid.uuid4()]), Card.is_archived.is_(False))
                      .order_by(Card.number))
    return [{"id": str(c.id), "number": c.number, "title": c.title} for c in rows]


@router.get("/boards/{board_id}/people")
def board_people(board_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Who a card of this board can be given to: its members first, then everyone else known."""
    board, _ = get_board(db, person, board_id)
    members = {m.email: m.name for m in db.scalars(select(BoardMember).where(BoardMember.board_id == board.id))}
    others = {m.email: m.name for m in db.scalars(select(Member).where(Member.org_id == person.org_id))}
    return [{"email": e, "name": n, "member": True} for e, n in sorted(members.items(), key=lambda x: x[1].lower())] + [
        {"email": e, "name": n, "member": False} for e, n in sorted(others.items(), key=lambda x: x[1].lower()) if e not in members]
