"""/api/leave: leave types, public holidays, requests and balances.

- Leave is counted in working days: the business's working days, minus public holidays.
- Annual leave gives each employee the business's annual days per calendar year; other types
  can have their own yearly days or none (decided case by case, e.g. sick or maternity leave).
- Staff ask for their own leave; owners and administrators ask for anyone (approved at once if
  they say so) and approve or reject. Approved leave can be cancelled; nothing is deleted.
"""

import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import calendar_link, notify
from ..auth import Person, current_person, manager
from ..models import Business, Employee, Holiday, LeaveRequest, LeaveType, utcnow
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import get_employee
from .growth import reports_of

router = APIRouter(prefix="/api")


# ---------- working days ----------

def holidays_between(db: Session, person: Person, start: date, end: date) -> dict[date, str]:
    rows = db.execute(select(Holiday.day, Holiday.name).where(Holiday.org_id == person.org_id, Holiday.day >= start,
                                                              Holiday.day <= end))
    return dict(rows.all())


def working_days(db: Session, person: Person, start: date, end: date) -> int:
    business = db.get(Business, person.org_id)
    off = holidays_between(db, person, start, end)
    count, day = 0, start
    while day <= end:
        if day.isoweekday() in business.working_days and day not in off:
            count += 1
        day += timedelta(days=1)
    return count


# ---------- leave types ----------

class LeaveTypeIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    days_per_year: int | None = Field(default=None, ge=0, le=366)
    paid: bool = True
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _entitlement(t: LeaveType, business: Business) -> int | None:
    return business.annual_leave_days if t.is_annual else t.days_per_year


def type_out(t: LeaveType, business: Business) -> dict:
    return {"id": str(t.id), "name": t.name, "days_per_year": _entitlement(t, business), "is_annual": t.is_annual,
            "paid": t.paid, "is_active": t.is_active}


@router.get("/leave/types")
def list_types(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    business = db.get(Business, person.org_id)
    rows = db.scalars(select(LeaveType).where(LeaveType.org_id == person.org_id)
                      .order_by(LeaveType.is_annual.desc(), LeaveType.name))
    return [type_out(t, business) for t in rows]


def _type(db: Session, person: Person, type_id: uuid.UUID) -> LeaveType:
    found = db.scalar(select(LeaveType).where(LeaveType.id == type_id, LeaveType.org_id == person.org_id))
    if found is None:
        raise problem(404, "not_found", "leave_type_id")
    return found


def _type_taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(LeaveType.id).where(LeaveType.org_id == person.org_id, func.lower(LeaveType.name) == name.lower())
    if exclude is not None:
        query = query.where(LeaveType.id != exclude)
    return db.scalar(query) is not None


@router.post("/leave/types", status_code=201)
def create_type(data: LeaveTypeIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _type_taken(db, person, data.name):
        raise problem(409, "name_taken", "name")
    t = LeaveType(org_id=person.org_id, name=data.name, days_per_year=data.days_per_year, is_annual=False,
                  paid=data.paid, is_active=data.is_active)
    db.add(t)
    db.commit()
    return type_out(t, db.get(Business, person.org_id))


@router.patch("/leave/types/{type_id}")
def update_type(type_id: uuid.UUID, data: LeaveTypeIn, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    t = _type(db, person, type_id)
    if _type_taken(db, person, data.name, exclude=t.id):
        raise problem(409, "name_taken", "name")
    t.name, t.paid, t.is_active = data.name, data.paid, data.is_active
    if not t.is_annual:  # annual leave follows the business's annual days
        t.days_per_year = data.days_per_year
    db.commit()
    return type_out(t, db.get(Business, person.org_id))


# ---------- public holidays ----------

class HolidayIn(BaseModel):
    day: date
    name: str = Field(min_length=1, max_length=80)


def easter(year: int) -> date:
    """Western Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(year, month, day)


def rwanda_holidays(year: int) -> list[tuple[date, str]]:
    """Rwanda's public holidays that fall on a known date. Eid al-Fitr and Eid al-Adha follow
    the moon and are announced each year: add them by hand."""
    first_friday_august = next(date(year, 8, d) for d in range(1, 8) if date(year, 8, d).isoweekday() == 5)
    sunday = easter(year)
    return [
        (date(year, 1, 1), "New Year's Day"), (date(year, 1, 2), "Day after New Year's Day"),
        (date(year, 2, 1), "National Heroes' Day"), (sunday - timedelta(days=2), "Good Friday"),
        (sunday + timedelta(days=1), "Easter Monday"),
        (date(year, 4, 7), "Genocide against the Tutsi Memorial Day"), (date(year, 5, 1), "Labour Day"),
        (date(year, 7, 1), "Independence Day"), (date(year, 7, 4), "Liberation Day"),
        (first_friday_august, "Umuganura Day"), (date(year, 8, 15), "Assumption Day"),
        (date(year, 12, 25), "Christmas Day"), (date(year, 12, 26), "Boxing Day"),
    ]


@router.get("/holidays")
def list_holidays(year: int = Query(default=None, ge=2000, le=2100), person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    year = year or today().year
    rows = db.scalars(select(Holiday).where(Holiday.org_id == person.org_id, Holiday.day >= date(year, 1, 1),
                                            Holiday.day <= date(year, 12, 31)).order_by(Holiday.day))
    return [{"id": str(h.id), "day": h.day.isoformat(), "name": h.name} for h in rows]


@router.post("/holidays", status_code=201)
def add_holiday(data: HolidayIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    existing = db.scalar(select(Holiday).where(Holiday.org_id == person.org_id, Holiday.day == data.day))
    if existing is not None:
        existing.name = data.name.strip()
    else:
        db.add(Holiday(org_id=person.org_id, day=data.day, name=data.name.strip()))
    db.commit()
    return {"ok": True}


@router.post("/holidays/rwanda")
def add_rwanda_holidays(year: int = Query(ge=2000, le=2100), person: Person = Depends(manager),
                        db: Session = Depends(tenant_db)):
    have = set(db.scalars(select(Holiday.day).where(Holiday.org_id == person.org_id)))
    added = 0
    for day, name in rwanda_holidays(year):
        if day not in have:
            db.add(Holiday(org_id=person.org_id, day=day, name=name))
            added += 1
    db.commit()
    return {"added": added}


@router.delete("/holidays/{holiday_id}", status_code=204)
def remove_holiday(holiday_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    h = db.scalar(select(Holiday).where(Holiday.id == holiday_id, Holiday.org_id == person.org_id))
    if h is not None:
        db.delete(h)
        db.commit()


# ---------- balances ----------

def balances(db: Session, person: Person, employee: Employee, year: int) -> list[dict]:
    business = db.get(Business, person.org_id)
    used = dict(db.execute(select(LeaveRequest.leave_type_id, func.sum(LeaveRequest.days)).where(
        LeaveRequest.employee_id == employee.id, LeaveRequest.status == "approved",
        LeaveRequest.start_date >= date(year, 1, 1), LeaveRequest.start_date <= date(year, 12, 31))
        .group_by(LeaveRequest.leave_type_id)).all())
    waiting = dict(db.execute(select(LeaveRequest.leave_type_id, func.sum(LeaveRequest.days)).where(
        LeaveRequest.employee_id == employee.id, LeaveRequest.status == "pending",
        LeaveRequest.start_date >= date(year, 1, 1), LeaveRequest.start_date <= date(year, 12, 31))
        .group_by(LeaveRequest.leave_type_id)).all())
    out = []
    for t in db.scalars(select(LeaveType).where(LeaveType.org_id == person.org_id, LeaveType.is_active.is_(True))
                        .order_by(LeaveType.is_annual.desc(), LeaveType.name)):
        entitled = _entitlement(t, business)
        taken, pending = int(used.get(t.id, 0)), int(waiting.get(t.id, 0))
        out.append({"leave_type_id": str(t.id), "name": t.name, "entitled": entitled, "taken": taken, "pending": pending,
                    "left": None if entitled is None else entitled - taken - pending})
    return out


@router.get("/employees/{employee_id}/leave")
def employee_leave(employee_id: uuid.UUID, year: int | None = None, person: Person = Depends(current_person),
                   db: Session = Depends(tenant_db)):
    employee = _allowed_employee(db, person, employee_id)
    year = year or today().year
    rows = db.scalars(select(LeaveRequest).where(LeaveRequest.employee_id == employee.id)
                      .order_by(LeaveRequest.start_date.desc()).limit(200))
    return {"year": year, "balances": balances(db, person, employee, year), "requests": [request_out(r) for r in rows]}


def _allowed_employee(db: Session, person: Person, employee_id: uuid.UUID) -> Employee:
    """Owners and administrators: anyone. Staff: only themselves."""
    if person.can_manage:
        return get_employee(db, person, employee_id)
    mine = my_employee(db, person)
    if mine is None or mine.id != employee_id:
        raise problem(404, "not_found", "employee_id")
    return mine


# ---------- requests ----------

def request_out(r: LeaveRequest) -> dict:
    return {"id": str(r.id), "employee_id": str(r.employee_id), "employee": r.employee.full_name,
            "employee_code": r.employee.code, "leave_type_id": str(r.leave_type_id), "leave_type": r.leave_type.name,
            "paid": r.leave_type.paid, "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
            "days": r.days, "reason": r.reason, "status": r.status, "requested_by": r.requested_by_name,
            "decided_by": r.decided_by_name, "decided_at": r.decided_at.isoformat() if r.decided_at else None,
            "decision_note": r.decision_note, "created_at": r.created_at.isoformat()}


class RequestIn(BaseModel):
    id: uuid.UUID | None = None  # asked on a phone offline: sent again, it is recorded once
    employee_id: uuid.UUID | None = None  # staff: empty (themselves)
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=300)
    approve: bool = False  # owners and administrators: record it as approved straight away


@router.get("/leave/requests")
def list_requests(status: Literal["pending", "approved", "rejected", "cancelled", "all"] = "pending",
                  person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    query = select(LeaveRequest).where(LeaveRequest.org_id == person.org_id)
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None:
            return []
        # Their own, and those of the people they lead (line managers and department heads decide them).
        query = query.where(LeaveRequest.employee_id.in_({mine.id} | reports_of(db, mine)))
    if status != "all":
        query = query.where(LeaveRequest.status == status)
    rows = db.scalars(query.order_by(LeaveRequest.start_date.desc()).limit(500))
    return [request_out(r) for r in rows]


@router.get("/leave/days")
def count_days(start: date, end: date, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """How many working days a period is, before asking."""
    if end < start or (end - start).days > 366:
        raise problem(422, "dates_in_order", "end_date")
    return {"days": working_days(db, person, start, end)}


@router.post("/leave/requests", status_code=201)
def ask_leave(data: RequestIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    if data.id and (known := db.get(LeaveRequest, data.id)) is not None and known.org_id == person.org_id:
        return request_out(known)
    if person.can_manage and data.employee_id is not None:
        employee = get_employee(db, person, data.employee_id)
    else:
        employee = my_employee(db, person)
        if employee is None:
            raise problem(404, "no_employee_record")
        if data.employee_id is not None and data.employee_id != employee.id:
            raise problem(404, "not_found", "employee_id")  # staff ask only for themselves
    if employee.status != "active":
        raise problem(409, "already_left")
    leave_type = _type(db, person, data.leave_type_id)
    if not leave_type.is_active:
        raise problem(409, "leave_type_inactive", "leave_type_id")
    if data.end_date < data.start_date or (data.end_date - data.start_date).days > 366:
        raise problem(422, "dates_in_order", "end_date")
    if data.start_date < employee.hire_date:
        raise problem(422, "before_hire", "start_date")
    days = working_days(db, person, data.start_date, data.end_date)
    if days == 0:
        raise problem(422, "no_working_days", "start_date")
    overlap = db.scalar(select(LeaveRequest.id).where(
        LeaveRequest.employee_id == employee.id, LeaveRequest.status.in_(("pending", "approved")),
        LeaveRequest.start_date <= data.end_date, LeaveRequest.end_date >= data.start_date).limit(1))
    if overlap is not None:
        raise problem(409, "leave_overlaps", "start_date")
    left = next((b["left"] for b in balances(db, person, employee, data.start_date.year)
                 if b["leave_type_id"] == str(leave_type.id)), None)
    if left is not None and days > left:
        raise problem(409, "not_enough_days", "end_date")
    approve = data.approve and person.can_manage
    request = LeaveRequest(id=data.id or uuid.uuid4(), org_id=person.org_id, employee_id=employee.id, leave_type_id=leave_type.id,
                           start_date=data.start_date, end_date=data.end_date, days=days, reason=clean(data.reason),
                           status="approved" if approve else "pending", requested_by_name=who(person))
    if approve:
        request.decided_by_id, request.decided_by_name, request.decided_at = person.user_id, who(person), utcnow()
    db.add(request)
    db.flush()
    business = db.get(Business, person.org_id)
    period = f"{data.start_date:%d %b %Y} to {data.end_date:%d %b %Y} ({days} day(s))"
    if approve:
        if employee != my_employee(db, person):
            notify.queue(db, person.org_id, employee.email, f"Leave recorded: {leave_type.name}",
                         f"Hello {employee.first_name},\n\n{who(person)} recorded your {leave_type.name} from {period}.",
                         "leave_decided", f"leave-decided:{request.id}")
    else:
        for to in notify.manager_or_hr(db, employee):
            notify.queue(db, person.org_id, to, f"Leave request: {employee.full_name}",
                         f"{employee.full_name} asks for {leave_type.name} from {period}."
                         + (f"\nReason: {request.reason}" if request.reason else "")
                         + f"\n\nDecide here: {notify.link(business.slug, '/leave')}", "leave_asked", f"leave-asked:{request.id}:{to}")
    db.commit()
    db.refresh(request)
    return request_out(request)


class DecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=300)


def _request(db: Session, person: Person, request_id: uuid.UUID) -> LeaveRequest:
    found = db.scalar(select(LeaveRequest).where(LeaveRequest.id == request_id, LeaveRequest.org_id == person.org_id)
                      .with_for_update())
    if found is None:
        raise problem(404, "not_found")
    return found


@router.post("/leave/requests/{request_id}/{decision}")
def decide(request_id: uuid.UUID, decision: Literal["approve", "reject", "cancel"], data: DecisionIn,
           person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    request = _request(db, person, request_id)
    mine = my_employee(db, person)
    own = mine is not None and mine.id == request.employee_id
    if decision == "cancel":
        # Staff cancel their own request before it is decided; managers cancel any (also approved leave).
        if not (person.can_manage or (own and request.status == "pending")):
            raise problem(403, "managers_only")
        if request.status not in ("pending", "approved"):
            raise problem(409, "already_decided")
        request.status = "cancelled"
    else:
        leads = mine is not None and request.employee_id in reports_of(db, mine)
        if own or not (person.can("people") or leads):
            raise problem(403, "managers_only")  # HR, or the person's line manager / department head; never your own
        if request.status != "pending":
            raise problem(409, "already_decided")
        if decision == "approve":
            # Still enough days (other leave may have been approved meanwhile).
            b = next((b for b in balances(db, person, request.employee, request.start_date.year)
                      if b["leave_type_id"] == str(request.leave_type_id)), None)
            if b is not None and b["entitled"] is not None and b["entitled"] - b["taken"] < request.days:
                raise problem(409, "not_enough_days")
        request.status = "approved" if decision == "approve" else "rejected"
    request.decided_by_id, request.decided_by_name, request.decided_at = person.user_id, who(person), utcnow()
    request.decision_note = clean(data.note)
    if not own and request.status in ("approved", "rejected", "cancelled"):
        e = request.employee
        word = {"approved": "approved", "rejected": "not approved", "cancelled": "cancelled"}[request.status]
        notify.queue(db, person.org_id, e.email, f"Your leave was {word}",
                     f"Hello {e.first_name},\n\nYour {request.leave_type.name} from {request.start_date:%d %b %Y} to "
                     f"{request.end_date:%d %b %Y} was {word} by {who(person)}."
                     + (f"\nNote: {request.decision_note}" if request.decision_note else "")
                     + f"\n\n{notify.link(db.get(Business, person.org_id).slug, '/leave')}", "leave_decided",
                     f"leave-{request.status}:{request.id}")
    db.commit()
    db.refresh(request)
    # Approved leave goes on the person's Nezal calendar; cancelled leave comes off it.
    key = f"leave:{request.id}"
    if request.status == "approved":
        calendar_link.put_item(person.org_id, request.employee.email, "hr", key,
                               f"{request.leave_type.name}: {request.employee.full_name}",
                               first_day=request.start_date, last_day=request.end_date,
                               link=notify.link(db.get(Business, person.org_id).slug, "/leave"))
    elif request.status == "cancelled":
        calendar_link.drop_item(person.org_id, "hr", key)
    return request_out(request)


def on_leave(db: Session, person: Person, day: date) -> dict[uuid.UUID, str]:
    """Employees on approved leave that day, with the leave type."""
    rows = db.execute(select(LeaveRequest.employee_id, LeaveType.name).join(LeaveType)
                      .where(LeaveRequest.org_id == person.org_id, LeaveRequest.status == "approved",
                             LeaveRequest.start_date <= day, LeaveRequest.end_date >= day))
    return dict(rows.all())


@router.get("/leave/calendar")
def whos_out(start: date, end: date, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Who is away between two days (at most 3 months), and the public holidays. Everyone sees who is out;
    the kind of leave is shown to HR and to the person themselves (sick leave is nobody else's business).
    HR also sees requests still waiting for a decision."""
    if end < start or (end - start).days > 93:
        raise problem(422, "dates_in_order", "end")
    mine = my_employee(db, person)
    statuses = ("approved", "pending") if person.can_manage else ("approved",)
    rows = db.scalars(select(LeaveRequest).join(Employee, LeaveRequest.employee_id == Employee.id).where(
        LeaveRequest.org_id == person.org_id, LeaveRequest.status.in_(statuses), Employee.status == "active",
        LeaveRequest.start_date <= end, LeaveRequest.end_date >= start)
        .order_by(LeaveRequest.start_date, Employee.first_name)).all()
    away = []
    for r in rows:
        e = r.employee
        shown = person.can_manage or (mine is not None and mine.id == e.id)
        away.append({"id": str(r.id), "employee_id": str(e.id), "employee": e.full_name,
                     "department": e.department.name if e.department else None,
                     "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(), "days": r.days,
                     "leave_type": r.leave_type.name if shown else None, "status": r.status})
    holidays = db.scalars(select(Holiday).where(Holiday.org_id == person.org_id, Holiday.day >= start, Holiday.day <= end)
                          .order_by(Holiday.day)).all()
    business = db.get(Business, person.org_id)
    return {"away": away, "holidays": [{"day": h.day.isoformat(), "name": h.name} for h in holidays],
            "work_days": sorted(business.working_days)}
