"""The rules of Nezal Tasks: who may do what on a board, the workflow (columns, sub-columns, WIP limits, lanes),
cards and their moves, initiatives' progress, OKR progress and health, and the board analytics (cumulative
flow, cycle time, throughput, aging work in progress)."""

import json
import statistics
import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .auth import Person as Signed
from .models import (
    DEFAULT_CARD_TYPES,
    INITIATIVE_TYPES,
    Board,
    BoardMember,
    Business,
    Card,
    CardEvent,
    Checkin,
    Column,
    KeyResult,
    Lane,
    Objective,
    Workspace,
    utcnow,
)


def _same(a, b) -> bool:
    norm = lambda v: None if v in ("", [], None) else json.dumps(v, sort_keys=True, default=str)  # noqa: E731
    return norm(a) == norm(b)


def three_way(current: dict, was: dict | None, wanted: dict, names: dict | None = None) -> dict:
    """A change made offline, with the fields as the person saw them (`was`). Fields only they changed are
    applied; fields only someone else changed keep the value on the server now; a field both changed (to
    different values) refuses the change (409, with the version on the server now) so the person can choose."""
    if not was:
        return wanted
    out, clashes = dict(wanted), []
    for k, before in was.items():
        if k not in current or k not in wanted or _same(current[k], before):
            continue
        if _same(wanted[k], before):
            out[k] = current[k]
        elif not _same(wanted[k], current[k]):
            clashes.append(k)
    if clashes:
        raise HTTPException(status_code=409, detail={"code": "changed_meanwhile", "fields": clashes, "current": current,
                                                     "names": names or {}})
    return out


def problem(status: int, code: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {})})


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def who(person: Signed) -> str:
    return (person.name or person.email)[:160]


# ---------- who may do what ----------

def board_role(db: Session, person: Signed, board: Board) -> str | None:
    """admin (business owners, administrators, Tasks managers: every board), manager, member, observer, or None.
    On an open board every staff member is at least a member."""
    if person.can_manage:
        return "admin"
    role = db.scalar(select(BoardMember.role).where(BoardMember.board_id == board.id,
                                                    BoardMember.email == person.email.lower()))
    return role or (None if board.is_private else "member")


def get_board(db: Session, person: Signed, board_id: uuid.UUID, need: str = "read") -> tuple[Board, str]:
    """The board and the person's role on it; 404 for boards they are not on. need: read, work (add and move
    cards) or manage (workflow, members)."""
    board = db.get(Board, board_id)
    role = board_role(db, person, board) if board is not None and board.org_id == person.org_id else None
    if role is None:
        raise problem(404, "not_found")
    if need == "work" and role == "observer":
        raise problem(403, "observers_read_only")
    if need == "manage" and role not in ("admin", "manager"):
        raise problem(403, "board_managers_only")
    return board, role


def visible_boards(db: Session, person: Signed) -> list[Board]:
    query = select(Board).where(Board.org_id == person.org_id)
    if not person.can_manage:
        mine = select(BoardMember.board_id).where(BoardMember.email == person.email.lower())
        query = query.where(or_(Board.is_private.is_(False), Board.id.in_(mine)))
    return list(db.scalars(query.order_by(Board.position, Board.name)))


# ---------- new boards ----------

def new_board(db: Session, person: Signed, workspace: Workspace, name: str, kind: str = "team",
              description: str | None = None) -> Board:
    """A board with a ready workflow: Requested (Backlog, Ready to start), In progress (Doing, Review; WIP 6),
    Done; one Standard lane and an Expedite lane; the person who made it manages it."""
    position = db.scalar(select(func.count()).select_from(Board).where(Board.workspace_id == workspace.id)) or 0
    board = Board(org_id=person.org_id, workspace_id=workspace.id, name=name, description=description, kind=kind,
                  card_types=[dict(t) for t in (INITIATIVE_TYPES if kind == "initiatives" else DEFAULT_CARD_TYPES)],
                  wip_policy="warn", is_private=False, position=position, is_archived=False)
    db.add(board)
    db.flush()

    def col(name: str, stage: str, pos: int, parent: Column | None = None, wip: int | None = None) -> Column:
        c = Column(org_id=person.org_id, board_id=board.id, parent_id=parent.id if parent else None, name=name,
                   stage=stage, position=pos, wip_limit=wip)
        db.add(c)
        db.flush()
        return c

    if kind == "initiatives":
        col("Planned", "requested", 0)
        col("In progress", "in_progress", 1, wip=5)
        col("Done", "done", 2)
    else:
        requested = col("Requested", "requested", 0)
        col("Backlog", "requested", 0, requested)
        col("Ready to start", "requested", 1, requested, wip=10)
        progress = col("In progress", "in_progress", 1, wip=6)
        col("Doing", "in_progress", 0, progress)
        col("Review", "in_progress", 1, progress)
        col("Done", "done", 2)
    db.add(Lane(org_id=person.org_id, board_id=board.id, name="Standard", color="#338ced", position=0))
    if kind != "initiatives":
        db.add(Lane(org_id=person.org_id, board_id=board.id, name="Expedite", color="#e5484d", position=1, wip_limit=2))
    if not person.can_manage:
        db.add(BoardMember(org_id=person.org_id, board_id=board.id, email=person.email.lower(), name=who(person), role="manager"))
    db.flush()
    return board


def starter(db: Session, org_id: uuid.UUID, person: Signed) -> None:
    """A new business opens on a workspace with a team board and an initiatives board, so nothing starts empty."""
    ws = Workspace(org_id=org_id, name="Company", description="Everyone's work in one place.", position=0)
    db.add(ws)
    db.flush()
    new_board(db, person, ws, "Initiatives", "initiatives", "The big pieces of work, followed across team boards.")
    new_board(db, person, ws, "Team board", "team", "Day-to-day work of the team.")


# ---------- workflow ----------

def columns_of(db: Session, board_id: uuid.UUID) -> list[Column]:
    return list(db.scalars(select(Column).where(Column.board_id == board_id).order_by(Column.position)))


def leaves(cols: list[Column]) -> list[Column]:
    """Columns that hold cards (no sub-columns), left to right."""
    parents = {c.parent_id for c in cols if c.parent_id}
    tops = sorted([c for c in cols if c.parent_id is None], key=lambda c: c.position)
    out = []
    for top in tops:
        kids = sorted([c for c in cols if c.parent_id == top.id], key=lambda c: c.position)
        out += kids if top.id in parents else [top]
    return out


def column_tree(cols: list[Column], counts: dict[uuid.UUID, int]) -> list[dict]:
    def one(c: Column) -> dict:
        kids = sorted([k for k in cols if k.parent_id == c.id], key=lambda k: k.position)
        n = sum(counts.get(k.id, 0) for k in kids) if kids else counts.get(c.id, 0)
        return {"id": str(c.id), "name": c.name, "stage": c.stage, "wip_limit": c.wip_limit, "description": c.description,
                "count": n, "over_limit": bool(c.wip_limit and n > c.wip_limit), "children": [one(k) for k in kids]}
    return [one(c) for c in sorted([c for c in cols if c.parent_id is None], key=lambda c: c.position)]


def wip_check(db: Session, board: Board, column: Column, lane: Lane, moving: Card | None) -> list[str]:
    """Limits the card would go over (column, its parent column, the lane). With the block policy that refuses
    the move; with warn it is allowed and the limits show red."""
    over = []

    def count(cond) -> int:
        q = select(func.count()).select_from(Card).where(Card.board_id == board.id, Card.is_archived.is_(False), cond)
        if moving is not None:
            q = q.where(Card.id != moving.id)
        return db.scalar(q) or 0

    if column.wip_limit and count(Card.column_id == column.id) + 1 > column.wip_limit:
        over.append(column.name)
    if column.parent_id:
        parent = db.get(Column, column.parent_id)
        kids = [c.id for c in db.scalars(select(Column).where(Column.parent_id == parent.id))]
        if parent.wip_limit and count(Card.column_id.in_(kids)) + 1 > parent.wip_limit:
            over.append(parent.name)
    if lane.wip_limit and column.stage == "in_progress":
        in_progress = [c.id for c in db.scalars(select(Column).where(Column.board_id == board.id, Column.stage == "in_progress"))]
        if count((Card.lane_id == lane.id) & Card.column_id.in_(in_progress)) + 1 > lane.wip_limit:
            over.append(lane.name)
    if over and board.wip_policy == "block":
        raise HTTPException(status_code=409, detail={"code": "wip_limit", "over": over})
    return over


def place(db: Session, card: Card, column: Column, lane: Lane, index: int | None) -> None:
    """Put the card at this index in its cell (column x lane), renumbering the cell."""
    others = list(db.scalars(select(Card).where(Card.board_id == card.board_id, Card.column_id == column.id,
                                                Card.lane_id == lane.id, Card.is_archived.is_(False), Card.id != card.id)
                             .order_by(Card.position)))
    index = len(others) if index is None else max(0, min(index, len(others)))
    others.insert(index, card)
    for i, c in enumerate(others):
        c.position = float(i)


def enter(card: Card, column: Column, now: datetime) -> None:
    """Dates that follow the card's stage: first start, done (cleared when it goes back), time in the column."""
    card.column_id, card.column_since = column.id, now
    if column.stage in ("in_progress", "done") and card.started_at is None:
        card.started_at = now
    card.done_at = now if column.stage == "done" else None


def next_number(db: Session, org_id: uuid.UUID) -> int:
    business = db.scalar(select(Business).where(Business.id == org_id).with_for_update())
    business.card_seq += 1
    return business.card_seq


def event(db: Session, card: Card, kind: str, by: str, data: dict | None = None, from_col=None, to_col=None,
          at: datetime | None = None) -> None:
    db.add(CardEvent(org_id=card.org_id, card_id=card.id, board_id=card.board_id, kind=kind, data=data or {}, by_name=by,
                     from_column_id=from_col, to_column_id=to_col, at=at or utcnow()))


# ---------- cards as the screens see them ----------

def age_days(card: Card, now: datetime) -> float:
    return round((now - card.column_since).total_seconds() / 86400, 1)


def card_out(card: Card, now: datetime, children: tuple[int, int] | None = None, parent: Card | None = None) -> dict:
    done_items = sum(1 for i in card.checklist or [] if i.get("done"))
    return {
        "id": str(card.id), "number": card.number, "board_id": str(card.board_id), "column_id": str(card.column_id),
        "lane_id": str(card.lane_id), "position": card.position, "title": card.title, "type_key": card.type_key,
        "priority": card.priority, "assignees": card.assignees or [], "owner_email": card.owner_email, "tags": card.tags or [],
        "size": card.size, "start_date": card.start_date.isoformat() if card.start_date else None,
        "due_date": card.due_date.isoformat() if card.due_date else None,
        "overdue": bool(card.due_date and card.done_at is None and card.due_date < now.date()),
        "due_soon": due_soon(card, now.date()),
        "blocked_reason": card.blocked_reason, "checklist_done": done_items, "checklist_total": len(card.checklist or []),
        "parent_id": str(card.parent_id) if card.parent_id else None,
        "parent": {"id": str(parent.id), "number": parent.number, "title": parent.title} if parent else None,
        "children_done": children[0] if children else 0, "children_total": children[1] if children else 0,
        "health": card.health, "key_result_id": str(card.key_result_id) if card.key_result_id else None,
        "age_days": age_days(card, now), "created_at": card.created_at.isoformat(),
        "started_at": card.started_at.isoformat() if card.started_at else None,
        "done_at": card.done_at.isoformat() if card.done_at else None, "is_archived": card.is_archived,
    }


def children_progress(db: Session, parent_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[int, int]]:
    """(done, total) children per parent card."""
    if not parent_ids:
        return {}
    rows = db.execute(select(Card.parent_id, Card.done_at.is_not(None), func.count()).where(
        Card.parent_id.in_(parent_ids), Card.is_archived.is_(False)).group_by(Card.parent_id, Card.done_at.is_not(None))).all()
    out: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0, 0])
    for pid, is_done, n in rows:
        out[pid][1] += n
        if is_done:
            out[pid][0] += n
    return {k: (v[0], v[1]) for k, v in out.items()}


# ---------- OKRs ----------

def kr_progress(kr: KeyResult) -> float:
    span = kr.target_value - kr.start_value
    if span == 0:
        return 1.0 if kr.current_value >= kr.target_value else 0.0
    return max(0.0, min(1.0, (kr.current_value - kr.start_value) / span))


def kr_health(kr: KeyResult, objective: Objective, today: date) -> str:
    """Set by hand, else from progress against the time gone: on track within 10 points of where it should be,
    at risk within 25, off track beyond."""
    if kr.health:
        return kr.health
    total = (objective.end_date - objective.start_date).days or 1
    elapsed = max(0.0, min(1.0, (today - objective.start_date).days / total))
    gap = elapsed - kr_progress(kr)
    return "on_track" if gap <= 0.10 else "at_risk" if gap <= 0.25 else "off_track"


def objective_out(db: Session, o: Objective, today: date) -> dict:
    krs = list(db.scalars(select(KeyResult).where(KeyResult.objective_id == o.id).order_by(KeyResult.position)))
    checkins = defaultdict(list)
    if krs:
        for c in db.scalars(select(Checkin).where(Checkin.key_result_id.in_([k.id for k in krs])).order_by(Checkin.at)):
            checkins[c.key_result_id].append({"value": c.value, "note": c.note, "by": c.by_name, "at": c.at.isoformat()})
    linked = dict(db.execute(select(Card.key_result_id, func.count()).where(
        Card.key_result_id.in_([k.id for k in krs] or [uuid.uuid4()]), Card.is_archived.is_(False)).group_by(Card.key_result_id)).all())
    out_krs = [{"id": str(k.id), "title": k.title, "unit": k.unit, "start_value": k.start_value, "target_value": k.target_value,
                "current_value": k.current_value, "owner_email": k.owner_email, "health": kr_health(k, o, today),
                "health_set": k.health is not None, "progress": round(kr_progress(k) * 100), "checkins": checkins[k.id],
                "cards": linked.get(k.id, 0)} for k in krs]
    progress = round(statistics.fmean([k["progress"] for k in out_krs])) if out_krs else 0
    healths = [k["health"] for k in out_krs]
    health = "off_track" if "off_track" in healths else "at_risk" if "at_risk" in healths else "on_track"
    return {"id": str(o.id), "workspace_id": str(o.workspace_id), "title": o.title, "description": o.description,
            "owner_email": o.owner_email, "period": o.period, "start_date": o.start_date.isoformat(),
            "end_date": o.end_date.isoformat(), "progress": progress, "health": health if out_krs else "on_track",
            "key_results": out_krs}


# ---------- analytics ----------

def analytics(db: Session, board: Board, days: int, now: datetime) -> dict:
    """Cumulative flow (cards per column at the end of each day), cycle time of finished cards (first start to
    done), lead time (made to done), throughput per week, aging of work in progress, and headline numbers."""
    cols = columns_of(db, board.id)
    leaf = leaves(cols)
    leaf_ids = [c.id for c in leaf]
    stage = {c.id: c.stage for c in cols}
    cards = list(db.scalars(select(Card).where(Card.board_id == board.id)))
    events = defaultdict(list)
    for e in db.scalars(select(CardEvent).where(CardEvent.board_id == board.id, CardEvent.kind.in_(("created", "moved", "archived")))
                        .order_by(CardEvent.at)):
        events[e.card_id].append(e)

    start = (now - timedelta(days=days - 1)).date()
    day_list = [start + timedelta(days=i) for i in range(days)]
    flow = {str(c): [0] * days for c in leaf_ids}
    for card in cards:
        timeline = []  # (time, column or None when archived)
        for e in events[card.id]:
            if e.kind == "created" and e.to_column_id:
                timeline.append((e.at, e.to_column_id))
            elif e.kind == "moved" and e.to_column_id:
                timeline.append((e.at, e.to_column_id))
            elif e.kind == "archived":
                timeline.append((e.at, None))
        if not timeline:
            timeline = [(card.created_at, card.column_id)]
        k = 0
        current = None
        for i, d in enumerate(day_list):
            end = datetime.combine(d, datetime.max.time(), tzinfo=timezone.utc)
            while k < len(timeline) and timeline[k][0] <= end:
                current = timeline[k][1]
                k += 1
            if current is not None and str(current) in flow:
                flow[str(current)][i] += 1

    finished = [c for c in cards if c.done_at and c.started_at and c.done_at.date() >= start and not c.is_archived]
    cycle = [{"id": str(c.id), "number": c.number, "title": c.title, "type_key": c.type_key, "done": c.done_at.date().isoformat(),
              "days": round((c.done_at - c.started_at).total_seconds() / 86400, 1),
              "lead_days": round((c.done_at - c.created_at).total_seconds() / 86400, 1)} for c in finished]
    cycle_days = sorted(x["days"] for x in cycle)

    def pct(values: list[float], p: float) -> float | None:
        if not values:
            return None
        i = min(len(values) - 1, max(0, round(p * (len(values) - 1))))
        return values[i]

    weeks: dict[str, int] = {}
    first_monday = start - timedelta(days=start.weekday())
    w = first_monday
    while w <= now.date():
        weeks[w.isoformat()] = 0
        w += timedelta(days=7)
    for c in finished:
        monday = c.done_at.date() - timedelta(days=c.done_at.date().weekday())
        if monday.isoformat() in weeks:
            weeks[monday.isoformat()] += 1

    active = [c for c in cards if not c.is_archived and stage.get(c.column_id) == "in_progress"]
    aging = sorted(({"id": str(c.id), "number": c.number, "title": c.title, "column_id": str(c.column_id),
                     "type_key": c.type_key, "blocked": bool(c.blocked_reason),
                     "age_days": round((now - (c.started_at or c.created_at)).total_seconds() / 86400, 1)} for c in active),
                   key=lambda x: -x["age_days"])
    open_cards = [c for c in cards if not c.is_archived and stage.get(c.column_id) != "done"]
    done_cards = [c for c in cards if not c.is_archived and stage.get(c.column_id) == "done"]
    total = len(open_cards) + len(done_cards)
    return {
        "days": [d.isoformat() for d in day_list],
        "columns": [{"id": str(c.id), "name": c.name, "stage": c.stage,
                     "parent": next((p.name for p in cols if p.id == c.parent_id), None)} for c in leaf],
        "flow": flow, "cycle": cycle,
        "cycle_p50": pct(cycle_days, 0.5), "cycle_p85": pct(cycle_days, 0.85),
        "throughput": [{"week": k, "cards": v} for k, v in weeks.items()],
        "aging": aging,
        "summary": {"active": len(active), "open": len(open_cards), "done": len(done_cards),
                    "done_in_period": len(finished), "blocked": sum(1 for c in open_cards if c.blocked_reason),
                    "overdue": sum(1 for c in open_cards if c.due_date and c.due_date < now.date()),
                    "completion": round(100 * len(done_cards) / total) if total else 0},
    }


# ---------- burndown and burn-up ----------

def burn(db: Session, cards: list[Card], start: date, target: date | None, today: date, measure: str = "cards") -> dict:
    """Day by day from start: the scope (cards there at the end of the day, not archived), the work done (in a done
    column) and what is left; the ideal line from what was left on the first day down to nothing on the target
    date; and a forecast of the finishing day at the pace of the period. measure "size" counts each card's size
    (a card without a size counts as 1)."""
    ids = [c.id for c in cards]
    weight = {c.id: (c.size or 1) if measure == "size" else 1 for c in cards}
    boards = {c.board_id for c in cards}
    stage: dict = {}
    events = defaultdict(list)
    if ids:
        moved_to = set(db.scalars(select(CardEvent.board_id).where(CardEvent.card_id.in_(ids)).distinct()))
        stage = dict(db.execute(select(Column.id, Column.stage).where(Column.board_id.in_(boards | moved_to))).all())
        for e in db.scalars(select(CardEvent).where(CardEvent.card_id.in_(ids), CardEvent.kind.in_(
                ("created", "moved", "archived", "restored"))).order_by(CardEvent.at)):
            events[e.card_id].append(e)
    end = max(today, target or today)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)][:400]
    past = [d for d in days if d <= today]
    scope = [0.0] * len(past)
    done = [0.0] * len(past)
    for c in cards:
        timeline = []  # (time, column, archived)
        for e in events[c.id]:
            if e.kind in ("created", "moved", "restored"):
                timeline.append((e.at, e.to_column_id or c.column_id, False))
            elif e.kind == "archived":
                timeline.append((e.at, None, True))
        if not timeline:
            timeline = [(c.created_at, c.column_id, False)]
        k, col, gone, born = 0, None, True, False
        for i, d in enumerate(past):
            edge = datetime.combine(d, datetime.max.time(), tzinfo=timezone.utc)
            while k < len(timeline) and timeline[k][0] <= edge:
                at, to, archived = timeline[k]
                born, gone = True, archived
                if not archived:
                    col = to
                k += 1
            if born and not gone:
                scope[i] += weight[c.id]
                if stage.get(col) == "done":
                    done[i] += weight[c.id]
    left = [s - d for s, d in zip(scope, done)]
    ideal: list[float | None] = []
    if target and target >= start and left:
        span = max(1, (target - start).days)
        ideal = [round(max(0.0, left[0] * (1 - (d - start).days / span)), 2) if d <= target else None for d in days]
    pace = (done[-1] - done[0]) / max(1, len(past) - 1) if len(past) > 1 else 0.0
    forecast = None
    if left and left[-1] <= 0:
        forecast = today.isoformat()
    elif pace > 0 and left:
        forecast = (today + timedelta(days=int(-(-left[-1] // pace)))).isoformat()
    pad = [None] * (len(days) - len(past))
    return {"days": [d.isoformat() for d in days], "measure": measure, "target": target.isoformat() if target else None,
            "scope": scope + pad, "done": done + pad, "left": left + pad, "ideal": ideal,
            "pace_per_day": round(pace, 2), "forecast": forecast,
            "summary": {"scope": scope[-1] if scope else 0, "done": done[-1] if done else 0, "left": left[-1] if left else 0}}


def due_soon(card: Card, today: date, days: int = 2) -> bool:
    return bool(card.due_date and card.done_at is None and 0 <= (card.due_date - today).days <= days)
