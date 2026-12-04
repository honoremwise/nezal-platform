"""The background worker: every few minutes, for every business, it tells a task's assignee, by an Inbox item and
an email:

- when its due date is 2 days away or nearer (PROJECTS_DUE_WARNING_DAYS), once per due date;
- when it is late (the due date has passed and it is not complete), once per due date.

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
from .models import Business, Project, ProjectMember, Task, utcnow

log = logging.getLogger("tasks.worker")


def business_ids() -> list[str]:
    with owner_engine().connect() as conn:
        return [str(r[0]) for r in conn.execute(text("SELECT id FROM businesses ORDER BY created_at"))]


def today_here(now: datetime | None = None) -> date:
    return (now or utcnow()).astimezone(ZoneInfo(get_settings().timezone)).date()


def run_for(org_id: str, today: date | None = None) -> int:
    settings = get_settings()
    today = today or today_here()
    sent = 0
    with tenant_session(org_id) as db:
        b = db.get(Business, org_id)
        if b is None:
            return 0
        live = select(Project.id).where(Project.is_archived.is_(False))
        tasks = db.scalars(select(Task).where(Task.org_id == b.id, Task.completed.is_(False), Task.due_date.is_not(None),
                                              Task.assignee_email.is_not(None),
                                              (Task.project_id.is_(None)) | (Task.project_id.in_(live)))).all()
        for t in tasks:
            left = (t.due_date - today).days
            if 0 <= left <= settings.due_warning_days:
                when = {0: "today", 1: "tomorrow"}.get(left, f"in {left} days")
                kind, subject = "due_soon", f"Due {when}: {t.name}"
                body = f"Your task {t.name} is due {when} ({t.due_date:%d %b %Y})."
            elif left < 0:
                kind, subject = "overdue", f"Late: {t.name}"
                body = f"Your task {t.name} was due on {t.due_date:%d %b %Y} and is not complete yet."
            else:
                continue
            sent += notify.tell(db, t.org_id, t.assignee_email, subject, f"{body}\n\n{notify.link(b.slug, f'/tasks/{t.id}')}", kind,
                                f"{kind}:{t.id}:{t.due_date}", task_id=t.id, project_id=t.project_id)
        # Projects close to their due date, or late: their owner and members hear it (once per due date).
        for p in db.scalars(select(Project).where(Project.org_id == b.id, Project.is_archived.is_(False),
                                                  Project.due_date.is_not(None))).all():
            if p.status == "complete":
                continue
            left = (p.due_date - today).days
            if 0 <= left <= settings.due_warning_days:
                when = {0: "today", 1: "tomorrow"}.get(left, f"in {left} days")
                kind, subject = "project_due_soon", f"Project due {when}: {p.name}"
                body = f"The project {p.name} is due {when} ({p.due_date:%d %b %Y})."
            elif left < 0:
                kind, subject = "project_overdue", f"Project late: {p.name}"
                body = f"The project {p.name} was due on {p.due_date:%d %b %Y} and is not complete yet."
            else:
                continue
            people = {m.email for m in db.scalars(select(ProjectMember).where(ProjectMember.project_id == p.id))}
            people |= {p.owner_email} if p.owner_email else set()
            for email in people:
                sent += notify.tell(db, p.org_id, email, subject, f"{body}\n\n{notify.link(b.slug, f'/projects/{p.id}/overview')}",
                                    kind, f"{kind}:{p.id}:{p.due_date}", project_id=p.id)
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
