"""Joining and leaving checklists: started by themselves, announced to whoever has tasks, and checked before pay.

A checklist marked "automatic" starts when someone is added (joining) or marked as having left (leaving). HR, the
manager and the employee are each told what is theirs. Before a pay run is approved, the people in their first pay
whose joining tasks due by the end of that period are not done, and the people in their final pay whose leaving
tasks due by then are not done, are listed; approving anyway needs a reason, kept in the change history.
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import notify
from .models import Business, Checklist, Employee, Task

KINDS = ("onboarding", "offboarding")


def _today() -> date:
    from .routes.api import today

    return today()


def start(db: Session, employee: Employee, kind: str, created_by: str, base: date | None = None) -> list[Task]:
    """Starts every automatic checklist of this kind not started yet for this person, and tells who has tasks."""
    base = base or (employee.hire_date if kind == "onboarding" else (employee.left_on or _today()))
    started = set(db.scalars(select(Task.checklist_id).where(Task.employee_id == employee.id, Task.checklist_id.is_not(None))))
    made: list[Task] = []
    for c in db.scalars(select(Checklist).where(Checklist.org_id == employee.org_id, Checklist.kind == kind,
                                                Checklist.automatic.is_(True)).order_by(Checklist.name)):
        if c.id in started:
            continue
        made += add(db, employee, c, created_by, base)
    if made:
        tell(db, employee, kind, made)
    return made


def add(db: Session, employee: Employee, c: Checklist, created_by: str, base: date) -> list[Task]:
    made = []
    for item in c.items:
        t = Task(org_id=employee.org_id, employee_id=employee.id, kind=c.kind, title=item.title, assignee=item.assignee,
                 due_date=base + timedelta(days=item.days), created_by=created_by, checklist_id=c.id)
        db.add(t)
        made.append(t)
    return made


def tell(db: Session, employee: Employee, kind: str, tasks: list[Task]) -> None:
    """HR, the manager and the employee each hear about their own tasks, in one message each (under the bell, and by
    email). Without a manager, HR also gets the manager's tasks."""
    business = db.get(Business, employee.org_id)
    if business is None:
        return
    what = "joining" if kind == "onboarding" else "leaving"
    batch = uuid.uuid4()
    hr = notify.to_hr(db, employee.org_id)
    managers = [a for a in notify.manager_or_hr(db, employee) if a != hr]
    by_address: dict[str, list[Task]] = {}
    for t in tasks:
        if t.assignee == "employee":
            targets = [employee.email] if employee.email else []
        elif t.assignee == "manager":
            targets = managers or [hr]
        else:
            targets = [hr]
        for address in targets:
            if address:
                by_address.setdefault(address, []).append(t)
    for address, mine in by_address.items():
        mine.sort(key=lambda t: t.due_date or date.max)
        lines = "\n".join(f"• {t.title}" + (f" (by {t.due_date.strftime('%d/%m/%Y')})" if t.due_date else "") for t in mine)
        if employee.email and address.lower() == employee.email.lower():
            subject = f"Your {what} tasks at {business.name}"
            body = f"Hello {employee.first_name},\n\nA few things for you to do:\n{lines}\n\n{notify.link(business.slug, '/')}"
        else:
            subject = f"{employee.full_name} is {what}: {len(mine)} task(s) for you"
            body = f"Tasks for {employee.full_name} ({what}):\n{lines}\n\n{notify.link(business.slug, f'/employees/{employee.id}')}"
        notify.queue(db, employee.org_id, address, subject, body, kind=f"tasks.{kind}",
                     key=f"tasks:{employee.id}:{kind}:{batch}:{address}")


def progress(db: Session, employee_id: uuid.UUID) -> dict:
    """{kind: {"done": n, "total": n, "overdue": n}} for the person's joining and leaving tasks."""
    out = {}
    for kind in KINDS:
        rows = db.execute(select(Task.done_at.is_not(None), Task.due_date).where(Task.employee_id == employee_id,
                                                                                 Task.kind == kind)).all()
        if rows:
            today = _today()
            out[kind] = {"done": sum(1 for d, _ in rows if d), "total": len(rows),
                         "overdue": sum(1 for d, due in rows if not d and due is not None and due < today)}
    return out


def open_before_pay(db: Session, run) -> list[dict]:
    """People in this pay run whose first or final pay it is, with checklist tasks due by the end of the period not
    done."""
    from .models import Payslip, PayrollRun

    found = []
    for slip in run.slips:
        e = db.get(Employee, slip.employee_id)
        if e is None:
            continue
        earlier = db.scalar(select(func.count(Payslip.id)).join(PayrollRun, Payslip.run_id == PayrollRun.id).where(
            Payslip.employee_id == e.id, PayrollRun.id != run.id, PayrollRun.status != "draft"))
        final = e.status == "left" and e.left_on is not None and e.left_on <= run.period_end
        kinds = (["onboarding"] if not earlier else []) + (["offboarding"] if final else [])
        for kind in kinds:
            open_tasks = db.scalars(select(Task).where(
                Task.employee_id == e.id, Task.kind == kind, Task.done_at.is_(None),
                (Task.due_date.is_(None)) | (Task.due_date <= run.period_end))).all()
            if open_tasks:
                found.append({"employee_id": str(e.id), "name": e.full_name, "kind": kind,
                              "pay": "first" if kind == "onboarding" else "final",
                              "tasks": [t.title for t in open_tasks]})
    return found
