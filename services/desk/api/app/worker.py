"""The background worker: every minute, for every business,

- warns the assignee (or the desk's agents) when a deadline is near (75% of the time used);
- escalates to the desk's leads when a deadline is missed, and marks it missed;
- reminds an approver once a day while a request waits for them;
- closes resolved tickets the requester did not answer within the company's days.

Every email has a key, so running it again sends nothing twice.
"""

import logging
import time as clock
from datetime import timedelta

from sqlalchemy import select, text

from . import notify, service
from .db import owner_engine, tenant_session
from .models import Business, Ticket, utcnow

log = logging.getLogger("desk.worker")
WARN_AT = 0.75


def business_ids() -> list[str]:
    with owner_engine().connect() as conn:
        return [str(r[0]) for r in conn.execute(text("SELECT id FROM businesses ORDER BY created_at"))]


def _people(db, t: Ticket) -> list[str]:
    return [t.assignee_email] if t.assignee_email else [a.email for a in service.agents_of(db, t.desk_id)]


def run_for(org_id: str, now=None) -> int:
    now = now or utcnow()
    sent = 0
    with tenant_session(org_id) as db:
        b = db.get(Business, org_id)
        if b is None:
            return 0
        tickets = db.scalars(select(Ticket).where(Ticket.org_id == b.id, Ticket.status.in_(("approval", "new", "open")))).all()
        for t in tickets:
            if t.status == "approval":
                a = service.waiting_approver(t)
                if a and now - t.updated_at > timedelta(days=1):
                    sent += notify.queue(db, b.id, a["email"], service.subject_line(t, f"Still waiting for your approval: {t.subject}"),
                                         f"{t.requester_name}'s request {service.ref(t)} still waits for you.\n"
                                         f"{notify.link(b.slug, f'/approvals/{t.id}')}", "approval_reminder",
                                         f"approve-remind:{t.id}:{a['email']}:{now:%Y-%m-%d}")
                continue
            if t.paused_at is not None:
                continue
            target = service.targets_of(t.desk)[t.priority]
            for which, deadline, minutes, done in (("respond", t.respond_by, target["respond"], t.first_response_at),
                                                    ("resolve", t.resolve_by, target["resolve"], t.resolved_at)):
                if done is not None:
                    continue
                if now > deadline:
                    if which == "respond":
                        t.respond_breached = True
                    else:
                        t.resolve_breached = True
                    for lead in service.leads_or_agents(db, t.desk_id):
                        sent += notify.queue(db, b.id, lead.email, service.subject_line(t, f"Late: {t.subject}"),
                                             f"{service.ref(t)} ({t.priority}, {t.desk.name}) missed its "
                                             f"{'first answer' if which == 'respond' else 'resolution'} deadline "
                                             f"({deadline:%d %b %H:%M} UTC). Assigned to: {t.assignee_name or 'nobody'}.\n"
                                             f"{service.agent_link(t, b.slug)}", "deadline_missed",
                                             f"late-{which}:{t.id}:{lead.email}:{int(deadline.timestamp())}")
                elif now >= deadline - timedelta(minutes=minutes * (1 - WARN_AT)):
                    for person in _people(db, t):
                        sent += notify.queue(db, b.id, person, service.subject_line(t, f"Due soon: {t.subject}"),
                                             f"{service.ref(t)} ({t.priority}) is due by {deadline:%d %b %H:%M} UTC "
                                             f"({'first answer' if which == 'respond' else 'resolution'}).\n"
                                             f"{service.agent_link(t, b.slug)}", "deadline_near",
                                             f"near-{which}:{t.id}:{person}:{int(deadline.timestamp())}")
        for t in db.scalars(select(Ticket).where(Ticket.org_id == b.id, Ticket.status == "resolved",
                                                 Ticket.resolved_at < now - timedelta(days=b.auto_close_days))):
            t.status, t.closed_at = "closed", now
            service.event(t, f"Closed: no answer {b.auto_close_days} days after it was resolved.")
        from .files import remove_unused
        remove_unused(db)
        db.commit()
    return sent


def run_once() -> int:
    total = 0
    for org_id in business_ids():
        try:
            total += run_for(org_id)
        except Exception:  # noqa: BLE001  (one business's problem must not stop the others)
            log.exception("worker failed for %s", org_id)
    return total


def forever(every: int = 60) -> None:
    while True:
        run_once()
        clock.sleep(every)
