"""Pay changes (raises, promotions, adjustments) with approval steps, and each person's pay history.

The company chooses its approval steps, in order: the person's line manager, HR, the owner (Settings). A
change is asked by HR or by the person's line manager; steps the asker may approve themselves count as approved.
Nobody approves their own pay. When the last step approves, the change becomes a new contract from its date
(the contract before it ends the day before), so payroll pays it from then on.

A change can give someone their own index value, an exception to the company's index value: they are then paid
the position's index x their value, and follow when the index changes. A change without one goes back to the
company's index value (or to the new salary, when it differs from the level salary).
"""

import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify
from ..audit import viewed
from ..auth import Person, current_person, manager
from ..models import Business, Contract, Department, Employee, PayChange, PayChangeStep, Position, monthly_salary
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import current_contract, get_employee, pay_group_of
from .growth import reports_of

router = APIRouter(prefix="/api")
# Who approves, in this order: the head of the department of the new position (moves only), HR, the CEO. Pay is
# never approved by a line manager: only HR (people who handle pay) asks, and money is decided by HR and the CEO.
# ("manager" is kept only for changes asked before this rule.)
STEPS = ("department_head", "hr", "owner")


def target_department(db: Session, change: PayChange) -> Department | None:
    """For a move: the department of the new position (if it is a move at all)."""
    if not change.new_position_id:
        return None
    pos = db.get(Position, change.new_position_id)
    return db.get(Department, pos.department_id) if pos is not None and pos.department_id else None


def _relation(db: Session, person: Person, e: Employee) -> str | None:
    mine = my_employee(db, person)
    if mine is not None and mine.id == e.id:
        return "self"
    if person.can("read_pay"):
        return "hr"
    if e.id in reports_of(db, mine):
        return "manager"
    return None


def can_approve(db: Session, person: Person, change: PayChange, step: str) -> bool:
    e = change.employee
    mine = my_employee(db, person)
    if mine is not None and mine.id == e.id:
        return False  # never your own pay
    if step == "manager":  # changes asked before department heads replaced line managers
        return mine is not None and e.manager_id == mine.id
    if step == "department_head":
        d = target_department(db, change)
        return mine is not None and d is not None and d.head_id == mine.id
    if step == "hr":
        return person.can("pay")
    return person.role == "owner"


def _needless(change: PayChange, step: str) -> bool:
    """A step nobody can take: no line manager (older changes); a raise without a move, or a new position whose
    department has no head (or whose head is the person themselves), for the department head."""
    from sqlalchemy.orm import object_session
    if step == "manager":
        return change.employee.manager_id is None
    if step == "department_head":
        d = target_department(object_session(change), change)
        return d is None or d.head_id is None or d.head_id == change.employee_id
    return False


def _skip(change: PayChange) -> None:
    while change.step < len(change.steps) and _needless(change, change.steps[change.step]):
        change.step += 1


def change_out(db: Session, c: PayChange, person: Person | None = None) -> dict:
    g = pay_group_of(db, c.employee)
    waiting = c.steps[c.step] if c.status == "pending" and c.step < len(c.steps) else None
    pct = round(100 * (c.new_salary - c.current_salary) / c.current_salary, 1) if c.current_salary else None
    return {"id": str(c.id), "employee_id": str(c.employee_id), "employee": c.employee.full_name, "reason": c.reason,
            "effective_date": c.effective_date.isoformat(), "pay_basis": c.pay_basis, "current_salary": c.current_salary,
            "new_salary": c.new_salary, "change_percent": pct, "current_title": c.current_title, "new_title": c.new_title,
            "current_index_value": c.current_index_value, "new_index_value": c.new_index_value,
            "note": c.note, "steps": c.steps, "step": c.step, "waiting_for": waiting, "status": c.status,
            "requested_by": c.requested_by, "created_at": c.created_at.isoformat(),
            "currency": g.currency if g else "RWF", "decimals": 2 if g and g.country == "US" else 0,
            "decisions": [{"step": d.step, "decision": d.decision, "note": d.note, "user_name": d.user_name,
                           "created_at": d.created_at.isoformat()} for d in c.decisions],
            "can_decide": bool(person and waiting and can_approve(db, person, c, waiting) and str(person.user_id) != c.requested_by_id
                               and all(d.user_id != str(person.user_id) for d in c.decisions))}


def _next_approvers(db: Session, c: PayChange) -> list[str]:
    if c.status != "pending" or c.step >= len(c.steps):
        return []
    step = c.steps[c.step]
    if step == "manager":
        m = c.employee.manager
        return [m.email] if m is not None and m.email else []
    if step == "department_head":
        d = target_department(db, c)
        head = db.get(Employee, d.head_id) if d is not None and d.head_id else None
        return [head.email] if head is not None and head.email else []
    if step == "owner":
        from ..models import HrSession
        return sorted(set(db.scalars(select(HrSession.email).where(HrSession.org_id == c.org_id, HrSession.role == "owner"))))
    hr = notify.to_hr(db, c.org_id)
    return [hr] if hr else []


def _tell_next(db: Session, c: PayChange) -> None:
    slug = db.get(Business, c.org_id).slug
    for to in _next_approvers(db, c):
        notify.queue(db, c.org_id, to, f"Pay change to approve: {c.employee.full_name}",
                     f"{c.requested_by} asks a pay change for {c.employee.full_name} from {c.effective_date:%d %b %Y} "
                     f"({c.reason.replace('_', ' ')}). Your approval is needed.\n\n{notify.link(slug, '/compensation')}",
                     "pay_change_approve", f"pay-change:{c.id}:{c.step}:{to}")


def _apply(db: Session, c: PayChange) -> None:
    """The approved change becomes a contract from its date."""
    e = c.employee
    base = current_contract(db, e.id, c.effective_date) or current_contract(db, e.id)
    if base is None:
        raise problem(409, "no_contract")
    later = db.scalar(select(Contract.id).where(Contract.employee_id == e.id, Contract.start_date >= c.effective_date).limit(1))
    if later is not None:
        raise problem(409, "contract_overlaps", "effective_date")
    for old in db.scalars(select(Contract).where(Contract.employee_id == e.id)):
        if old.end_date is None or old.end_date >= c.effective_date:
            old.end_date = c.effective_date - timedelta(days=1)
    new = Contract(org_id=c.org_id, employee_id=e.id, kind=base.kind, job_title=c.new_title or base.job_title,
                   start_date=c.effective_date, end_date=base.end_date if base.end_date and base.end_date >= c.effective_date else None,
                   probation_end=None, position_id=c.new_position_id or base.position_id, pay_basis=base.pay_basis,
                   gross_salary=c.new_salary if base.pay_basis == "salary" else 0, index_value=c.new_index_value,
                   hourly_rate=c.new_salary if base.pay_basis == "hourly" else None, hours_per_week=base.hours_per_week,
                   note=f"Pay change ({c.reason.replace('_', ' ')})" + (f": {c.note}" if c.note else ""), user_name=c.requested_by)
    if base.kind == "fixed_term" and new.end_date is None:
        new.kind = "permanent"
    pos = db.get(Position, new.position_id) if new.position_id else None
    # An approved salary different from the level salary is this person's own; the level's amount follows the level.
    if c.new_index_value and pos is not None and pos.index:
        new.gross_salary = pos.index * c.new_index_value  # their own index value: follows the index
    new.own_salary = bool(not c.new_index_value and new.pay_basis == "salary" and pos is not None and pos.scale_id
                          and pos.basic and new.gross_salary != pos.basic)
    db.add(new)
    db.flush()
    c.contract_id, c.status = new.id, "approved"
    if new.job_title:
        e.job_title = new.job_title


def _asked(db: Session, person: Person, c: PayChange) -> None:
    """Whoever asks never approves their own request. Asking as the department head or as the owner counts as that
    step's say (it is their proposal); everything else needs other people, and at least one other person always."""
    _skip(c)
    mine = [s for s in c.steps if s in ("department_head", "owner") and can_approve(db, person, c, s)]
    for s in mine:
        c.decisions.append(PayChangeStep(org_id=c.org_id, step=s, decision="approved", note="Asked by them",
                                         user_name=who(person), user_id=str(person.user_id)))
    rest = [s for s in c.steps if s not in mine]
    c.steps = rest or ["hr"]
    c.step = 0
    _skip(c)
    if c.step >= len(c.steps):  # nothing left for anyone else: HR checks it
        c.steps, c.step = ["hr"], 0
    _tell_next(db, c)


def _advance(db: Session, person: Person, c: PayChange) -> None:
    """After a step is approved: the next step (another person), or the change applies."""
    _skip(c)
    if c.step >= len(c.steps):
        _apply(db, c)
        hr = notify.to_hr(db, c.org_id)
        notify.queue(db, c.org_id, hr, f"Pay change approved: {c.employee.full_name}",
                     f"The pay change for {c.employee.full_name} from {c.effective_date:%d %b %Y} is approved and in their "
                     f"contract now.", "pay_change_done", f"pay-change-done:{c.id}")
    else:
        _tell_next(db, c)


class ChangeIn(BaseModel):
    employee_id: uuid.UUID
    reason: Literal["merit", "promotion", "cost_of_living", "market", "correction", "other"] = "merit"
    effective_date: date
    new_salary: int = Field(default=0, ge=0, le=2_000_000_000)  # monthly salary (or hourly rate), in the smallest unit
    # Instead of a salary: this person's own index value (an exception); the new salary is the index x this value.
    new_index_value: int | None = Field(default=None, gt=0, le=100_000_000)
    new_title: str | None = Field(default=None, max_length=80)
    new_position_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=1000)


@router.post("/pay-changes", status_code=201)
def ask_change(data: ChangeIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = db.scalar(select(Employee).where(Employee.id == data.employee_id, Employee.org_id == person.org_id))
    if e is None or _relation(db, person, e) not in ("hr", "manager"):
        raise problem(404, "not_found", "employee_id")
    if (person.hr_role or person.base_role) == "auditor":
        raise problem(403, "read_only")
    if _relation(db, person, e) != "hr" or not person.can("pay"):
        raise problem(403, "pay_change_hr_only")  # raises and moves are started by HR, never by a line manager
    if e.status != "active":
        raise problem(409, "already_left")
    contract = current_contract(db, e.id, data.effective_date) or current_contract(db, e.id)
    if contract is None:
        raise problem(409, "no_contract")
    if data.effective_date < contract.start_date:
        raise problem(422, "contract_before_hire", "effective_date")
    if data.new_position_id and db.scalar(select(Position.id).where(Position.id == data.new_position_id,
                                                                     Position.org_id == person.org_id)) is None:
        raise problem(404, "not_found", "new_position_id")
    if db.scalar(select(PayChange.id).where(PayChange.employee_id == e.id, PayChange.status == "pending").limit(1)):
        raise problem(409, "pay_change_pending")
    current = monthly_salary(contract) if contract.pay_basis == "salary" else (contract.hourly_rate or 0)
    new_salary = data.new_salary
    if data.new_index_value is not None:
        pos_id = data.new_position_id or contract.position_id
        pos = db.get(Position, pos_id) if pos_id else None
        if contract.pay_basis != "salary" or pos is None or not pos.scale_id or not pos.index:
            raise problem(422, "index_value_needs_scale", "new_index_value")
        new_salary = pos.index * data.new_index_value
    elif "new_salary" not in data.model_fields_set:
        # No new amount: a move to a position pays that position's salary (its level salary on a scale), and follows it.
        pos = db.get(Position, data.new_position_id) if data.new_position_id else None
        if contract.pay_basis != "salary" or pos is None or not pos.basic:
            raise problem(422, "required", "new_salary")
        new_salary = pos.basic
    steps = [s for s in (db.get(Business, person.org_id).pay_change_steps or ["hr"]) if s in STEPS] or ["hr"]
    c = PayChange(org_id=person.org_id, employee_id=e.id, employee=e, reason=data.reason, effective_date=data.effective_date,
                  pay_basis=contract.pay_basis, current_salary=current, new_salary=new_salary,
                  current_index_value=contract.index_value if not contract.own_salary else None,
                  new_index_value=data.new_index_value,
                  current_title=contract.job_title, new_title=clean(data.new_title), new_position_id=data.new_position_id,
                  note=clean(data.note), steps=steps, step=0, status="pending", requested_by=who(person),
                  requested_by_id=str(person.user_id))
    db.add(c)
    db.flush()
    _asked(db, person, c)
    db.commit()
    return change_out(db, c, person)


def _visible(db: Session, person: Person, c: PayChange) -> bool:
    if _relation(db, person, c.employee) in ("hr", "manager") or str(person.user_id) == c.requested_by_id:
        return True
    if "department_head" in (c.steps or []):  # the head of the department the person moves into
        mine = my_employee(db, person)
        d = target_department(db, c)
        return mine is not None and d is not None and d.head_id == mine.id
    return False


@router.get("/pay-changes")
def list_changes(status: str | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(PayChange).where(PayChange.org_id == person.org_id)
    if status in ("pending", "approved", "rejected", "cancelled"):
        query = query.where(PayChange.status == status)
    rows = db.scalars(query.order_by(PayChange.created_at.desc()).limit(500)).all()
    return [change_out(db, c, person) for c in rows if _visible(db, person, c)]


def _change(db: Session, person: Person, change_id: uuid.UUID) -> PayChange:
    c = db.scalar(select(PayChange).where(PayChange.id == change_id, PayChange.org_id == person.org_id).with_for_update())
    if c is None or not _visible(db, person, c):
        raise problem(404, "not_found")
    return c


class DecideIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@router.post("/pay-changes/{change_id}/{decision}")
def decide(change_id: uuid.UUID, decision: Literal["approve", "reject", "cancel"], data: DecideIn,
           person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    c = _change(db, person, change_id)
    if c.status != "pending":
        raise problem(409, "already_decided")
    if decision == "cancel":
        if not (person.can("pay") or str(person.user_id) == c.requested_by_id):
            raise problem(403, "forbidden")
        c.status = "cancelled"
    else:
        step = c.steps[c.step]
        if str(person.user_id) == c.requested_by_id:
            raise problem(409, "approve_other_person")  # never your own request
        if any(d.user_id == str(person.user_id) for d in c.decisions):
            raise problem(409, "approved_one_step")  # each step is a different person
        if not can_approve(db, person, c, step):
            raise problem(403, "not_your_step")
        if decision == "reject":
            c.decisions.append(PayChangeStep(org_id=c.org_id, step=step, decision="rejected", note=clean(data.note), user_name=who(person),
                                             user_id=str(person.user_id)))
            c.status = "rejected"
            notify.queue(db, c.org_id, notify.to_hr(db, c.org_id), f"Pay change not approved: {c.employee.full_name}",
                         f"{who(person)} did not approve the pay change for {c.employee.full_name}."
                         + (f"\nNote: {clean(data.note)}" if data.note else ""), "pay_change_rejected", f"pay-change-no:{c.id}")
        else:
            c.decisions.append(PayChangeStep(org_id=c.org_id, step=step, decision="approved", note=clean(data.note), user_name=who(person),
                                             user_id=str(person.user_id)))
            c.step += 1
            _advance(db, person, c)
    db.commit()
    return change_out(db, c, person)


@router.get("/employees/{employee_id}/pay-history")
def pay_history(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Pay over time: each contract's pay and the change from the one before, with the reason when it came from a
    pay change. For HR, the person's line managers, and the person."""
    e = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.org_id == person.org_id))
    if e is None or _relation(db, person, e) is None:
        raise problem(404, "not_found")
    viewed(db, person, e.id, "pay_history")
    g = pay_group_of(db, e)
    reasons = {c.contract_id: c for c in db.scalars(select(PayChange).where(PayChange.employee_id == e.id, PayChange.contract_id.is_not(None)))}
    rows, previous = [], None
    for k in db.scalars(select(Contract).where(Contract.employee_id == e.id).order_by(Contract.start_date)):
        pay = monthly_salary(k) if k.pay_basis == "salary" else (k.hourly_rate or 0)
        change = reasons.get(k.id)
        rows.append({"contract_id": str(k.id), "start_date": k.start_date.isoformat(), "end_date": k.end_date.isoformat() if k.end_date else None,
                     "job_title": k.job_title, "pay_basis": k.pay_basis, "pay": pay,
                     "change_percent": round(100 * (pay - previous) / previous, 1) if previous else None,
                     "reason": change.reason if change else None, "approved_by": [d.user_name for d in change.decisions] if change else [],
                     "current": k.start_date <= today() and (k.end_date is None or k.end_date >= today())})
        previous = pay
    rows.reverse()
    return {"employee": e.full_name, "currency": g.currency if g else "RWF", "decimals": 2 if g and g.country == "US" else 0,
            "history": rows, "pending": [change_out(db, c) for c in db.scalars(select(PayChange).where(
                PayChange.employee_id == e.id, PayChange.status == "pending"))] if _relation(db, person, e) != "self" else []}


class StepsIn(BaseModel):
    steps: list[Literal["department_head", "hr", "owner"]] = Field(min_length=1, max_length=3)


@router.get("/settings/pay-change-steps")
def get_steps(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return {"steps": db.get(Business, person.org_id).pay_change_steps}


@router.put("/settings/pay-change-steps")
def set_steps(data: StepsIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """In the order department head, HR, owner; changes the steps of pay changes asked from now on."""
    chosen = [s for s in STEPS if s in data.steps]
    b = db.get(Business, person.org_id)
    b.pay_change_steps = chosen
    db.commit()
    return {"steps": chosen}
