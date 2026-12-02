"""The background worker: every few minutes, for every business, it tells the people on a card (its assignees and
owner, else the board's managers), by a bell notice and an email:

- when its due date is 2 days away or nearer (TASKS_DUE_WARNING_DAYS), once per due date;
- when it is late (the due date has passed and it is not done), once per due date.

Every notice and email has a key, so running it again sends nothing twice; a new due date warns again.
"""

import logging
import time as clock
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from . import notify
from .config import get_settings
from .db import owner_engine, tenant_session
from .models import Board, BoardMember, Business, Card, Column, utcnow

log = logging.getLogger("tasks.worker")


def business_ids() -> list[str]:
    with owner_engine().connect() as conn:
        return [str(r[0]) for r in conn.execute(text("SELECT id FROM businesses ORDER BY created_at"))]


def today_here(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(ZoneInfo(get_settings().timezone)).date()


def _people(db, card: Card) -> list[str]:
    people = list(dict.fromkeys([*(card.assignees or []), *([card.owner_email] if card.owner_email else [])]))
    if people:
        return people
    return list(db.scalars(select(BoardMember.email).where(BoardMember.board_id == card.board_id, BoardMember.role == "manager")))


def run_for(org_id: str, today: date | None = None) -> int:
    settings = get_settings()
    today = today or today_here()
    sent = 0
    with tenant_session(org_id) as db:
        b = db.get(Business, org_id)
        if b is None:
            return 0
        done_cols = select(Column.id).where(Column.stage == "done")
        live_boards = select(Board.id).where(Board.is_archived.is_(False))
        cards = db.scalars(select(Card).where(Card.org_id == b.id, Card.is_archived.is_(False), Card.due_date.is_not(None),
                                              Card.column_id.not_in(done_cols), Card.board_id.in_(live_boards))).all()
        for c in cards:
            left = (c.due_date - today).days
            if 0 <= left <= settings.due_warning_days:
                when = {0: "today", 1: "tomorrow"}.get(left, f"in {left} days")
                kind, subject = "due_soon", f"[#{c.number}] Due {when}: {c.title}"
                body = f"Card #{c.number} {c.title} is due {when} ({c.due_date:%d %b %Y})."
            elif left < 0:
                kind, subject = "overdue", f"[#{c.number}] Late: {c.title}"
                body = f"Card #{c.number} {c.title} was due on {c.due_date:%d %b %Y} and is not done yet."
            else:
                continue
            link = notify.link(b.slug, f"/cards/{c.id}")
            for email in _people(db, c):
                sent += notify.tell(db, c, email, subject, f"{body}\n\n{link}", kind, f"{kind}:{c.id}:{c.due_date}:{email}")
        db.commit()
    return sent


def run_once() -> int:
    total = 0
    for org_id in business_ids():
        try:
            total += run_for(org_id)
        except Exception:  # noqa: BLE001 - one business never stops the others
            log.exception("deadline reminders failed for %s", org_id)
    return total


def forever() -> None:
    every = max(60, get_settings().worker_every_seconds)
    log.info("tasks worker started: deadline reminders every %s s", every)
    while True:
        sent = run_once()
        if sent:
            log.info("deadline reminders: %s emails", sent)
        clock.sleep(every)
