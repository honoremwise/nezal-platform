"""The daily reminders, for every company:

- training due in 7 days, due tomorrow, and overdue (once a week);
- reviews to finish: 3 days before the due date and once overdue, to the employee and to the manager;
- leave requests waiting more than 2 days for a decision, to the manager and HR;
- fixed-term contracts ending within 30 days, and probation ending within 14 days, to HR;
- and whatever else other parts register (signatures, feedback, raises...).

Run it as often as you like (docker compose runs it every few hours): each reminder goes out once.
"""

from collections.abc import Callable
from datetime import date, timedelta

from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from . import notify
from .config import get_settings
from .db import tenant_session
from .models import Business, Contract, Course, Employee, Enrollment, LeaveRequest, Review, ReviewCycle

# Other parts add their own daily reminders here: fn(db, business, today) -> number queued.
EXTRA: list[Callable[[Session, Business, date], int]] = []


def business_ids() -> list[str]:
    """Every company. Read as the table owner (row-level security lets the owner list them)."""
    owner = create_engine(get_settings().database_url)
    try:
        with owner.connect() as conn:
            return [str(r[0]) for r in conn.execute(text("SELECT id FROM businesses ORDER BY created_at"))]
    finally:
        owner.dispose()


def show(d: date) -> str:
    return d.strftime("%d %b %Y")


def training(db: Session, b: Business, today: date) -> int:
    n = 0
    rows = db.scalars(select(Enrollment).join(Course).join(Employee, Enrollment.employee_id == Employee.id).where(
        Enrollment.org_id == b.id, Enrollment.completed_on.is_(None), Enrollment.due_date.is_not(None),
        Course.is_active.is_(True), Employee.status == "active")).all()
    url = notify.link(b.slug, "/my-training")
    for e in rows:
        left = (e.due_date - today).days
        course, who = e.course.name, e.employee
        if left in (7, 1):
            n += notify.queue(db, b.id, who.email, f"Reminder: {course} is due {show(e.due_date)}",
                              f"Hello {who.first_name},\n\nThe training \"{course}\" is due on {show(e.due_date)}.\n"
                              f"Open it here: {url}", "training_due", f"train-due-{left}:{e.id}:{e.due_date}")
        elif left < 0:
            week = today.isocalendar()
            n += notify.queue(db, b.id, who.email, f"Overdue: {course}",
                              f"Hello {who.first_name},\n\nThe training \"{course}\" was due on {show(e.due_date)} and is "
                              f"not done yet.\nOpen it here: {url}", "training_overdue", f"train-late:{e.id}:{week[0]}-{week[1]}")
    return n


def reviews(db: Session, b: Business, today: date) -> int:
    n = 0
    rows = db.scalars(select(Review).join(ReviewCycle).join(Employee, Review.employee_id == Employee.id).where(
        Review.org_id == b.id, ReviewCycle.status == "open", ReviewCycle.due_date.is_not(None), Employee.status == "active")).all()
    for r in rows:
        due, cycle, who = r.cycle.due_date, r.cycle.name, r.employee
        left = (due - today).days
        stage = "soon" if 0 <= left <= 3 else "late" if left < 0 else None
        if stage is None:
            continue
        if r.self_done_at is None:
            n += notify.queue(db, b.id, who.email, f"{'Overdue' if stage == 'late' else 'Reminder'}: your review {cycle}",
                              f"Hello {who.first_name},\n\nYour part of the review \"{cycle}\" is due on {show(due)}.\n"
                              f"Open it here: {notify.link(b.slug, '/')}", "review_due", f"review-self-{stage}:{r.id}")
        if r.manager_done_at is None:
            hr = notify.to_hr(db, b.id)
            for to in notify.manager_or_hr(db, who):
                url = notify.link(b.slug, f"/employees/{who.id}" if to == hr else "/my-team")
                n += notify.queue(db, b.id, to, f"{'Overdue' if stage == 'late' else 'Reminder'}: review of {who.full_name}",
                                  f"The review \"{cycle}\" of {who.full_name} is due on {show(due)} and still needs the "
                                  f"manager's part.\nOpen it here: {url}", "review_due", f"review-mgr-{stage}:{r.id}:{to}")
    return n


def leave(db: Session, b: Business, today: date) -> int:
    n = 0
    rows = db.scalars(select(LeaveRequest).where(LeaveRequest.org_id == b.id, LeaveRequest.status == "pending")).all()
    for r in rows:
        if (today - r.created_at.date()).days < 2:
            continue
        who = r.employee
        for to in notify.manager_or_hr(db, who):
            n += notify.queue(db, b.id, to, f"Waiting for a decision: leave of {who.full_name}",
                              f"{who.full_name} asked for {r.leave_type.name} from {show(r.start_date)} to {show(r.end_date)} "
                              f"({r.days} day(s)) and is waiting for a decision.\nDecide here: {notify.link(b.slug, '/leave')}",
                              "leave_waiting", f"leave-wait:{r.id}:{to}")
    return n


def contracts(db: Session, b: Business, today: date) -> int:
    hr = notify.to_hr(db, b.id)
    if not hr:
        return 0
    n = 0
    rows = db.scalars(select(Contract).join(Employee, Contract.employee_id == Employee.id).where(
        Contract.org_id == b.id, Employee.status == "active")).all()
    for c in rows:
        who = db.get(Employee, c.employee_id)
        url = notify.link(b.slug, f"/employees/{c.employee_id}")
        if c.end_date and 0 <= (c.end_date - today).days <= 30:
            n += notify.queue(db, b.id, hr, f"Contract ending: {who.full_name} on {show(c.end_date)}",
                              f"The contract of {who.full_name} ends on {show(c.end_date)}. Renew it or plan the leaving.\n{url}",
                              "contract_ending", f"contract-end:{c.id}:{c.end_date}")
        if c.probation_end and 0 <= (c.probation_end - today).days <= 14:
            n += notify.queue(db, b.id, hr, f"Probation ending: {who.full_name} on {show(c.probation_end)}",
                              f"The probation of {who.full_name} ends on {show(c.probation_end)}.\n{url}",
                              "probation_ending", f"probation-end:{c.id}:{c.probation_end}")
    return n


CHECKS: list[Callable[[Session, Business, date], int]] = [training, reviews, leave, contracts]


def run_for(org_id: str, today: date) -> int:
    from .routes.learning import sync

    with tenant_session(org_id) as db:
        b = db.get(Business, org_id)
        if b is None:
            return 0  # emails off: the reminders still go under the bell
        for c in db.scalars(select(Course).where(Course.org_id == b.id, Course.is_active.is_(True), Course.audience != "none")):
            sync(db, c)  # new joiners get their training (and its email) even if nobody opened the page
        from .models import SignDocument
        from .routes import consultants, feedback, signing

        for d in db.scalars(select(SignDocument).where(SignDocument.org_id == b.id, SignDocument.status == "open")):
            signing.sync(db, d)  # people who joined since get the documents meant for them
        from .routes.payroll import auto_payroll

        auto_payroll(db, b, today)  # the month's payroll, made automatically from the company's chosen day
        total = sum(check(db, b, today) for check in CHECKS + EXTRA + [signing.due_reminders, feedback.due_reminders, consultants.due_reminders])
        db.commit()
        return total


def run(today: date | None = None) -> dict[str, int]:
    from .routes.api import today as today_

    day = today or today_()
    return {org: run_for(org, day) for org in business_ids()}
