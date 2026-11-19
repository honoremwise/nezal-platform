"""/api/attendance: who was at work, marked by hand each day (fingerprint devices come later).

The day's sheet lists everyone employed that day, with approved leave and public holidays
already shown, so only the rest need marking.
"""

import uuid
from datetime import date, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import Attendance, Business, Employee
from .api import clean, problem, tenant_db, today, who
from .leave import holidays_between, on_leave

router = APIRouter(prefix="/api/attendance")


def employed_on(db: Session, person: Person, day: date) -> list[Employee]:
    return db.scalars(select(Employee).where(
        Employee.org_id == person.org_id, Employee.hire_date <= day,
        or_(Employee.left_on.is_(None), Employee.left_on >= day)).order_by(Employee.first_name, Employee.last_name)).all()


@router.get("")
def day_sheet(day: date | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    day = day or today()
    business = db.get(Business, person.org_id)
    holiday = holidays_between(db, person, day, day).get(day)
    leave = on_leave(db, person, day)
    marked = {a.employee_id: a for a in db.scalars(select(Attendance).where(
        Attendance.org_id == person.org_id, Attendance.day == day))}
    rows = []
    for e in employed_on(db, person, day):
        a = marked.get(e.id)
        rows.append({"employee_id": str(e.id), "code": e.code, "name": e.full_name,
                     "department": e.department.name if e.department else None, "on_leave": leave.get(e.id),
                     "status": a.status if a else None,
                     "check_in": a.check_in.strftime("%H:%M") if a and a.check_in else None,
                     "check_out": a.check_out.strftime("%H:%M") if a and a.check_out else None,
                     "note": a.note if a else None, "marked_by": a.user_name if a else None})
    return {"day": day.isoformat(), "working_day": day.isoweekday() in business.working_days and holiday is None,
            "holiday": holiday, "rows": rows}


class MarkIn(BaseModel):
    employee_id: uuid.UUID
    status: Literal["present", "late", "half_day", "absent", "off"] | None  # empty: clear the mark
    check_in: time | None = None
    check_out: time | None = None
    note: str | None = Field(default=None, max_length=200)


class SheetIn(BaseModel):
    day: date
    rows: list[MarkIn] = Field(min_length=1, max_length=2000)


@router.put("")
def save_sheet(data: SheetIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if data.day > today():
        raise problem(422, "future_day", "day")
    employed = {e.id for e in employed_on(db, person, data.day)}
    existing = {a.employee_id: a for a in db.scalars(select(Attendance).where(
        Attendance.org_id == person.org_id, Attendance.day == data.day))}
    for i, row in enumerate(data.rows):
        if row.employee_id not in employed:
            raise problem(422, "not_employed_that_day", f"rows.{i}.employee_id")
        if row.check_in and row.check_out and row.check_out < row.check_in:
            raise problem(422, "times_in_order", f"rows.{i}.check_out")
        a = existing.get(row.employee_id)
        if row.status is None:
            if a is not None:
                db.delete(a)
            continue
        if a is None:
            a = Attendance(org_id=person.org_id, employee_id=row.employee_id, day=data.day)
            db.add(a)
        a.status, a.check_in, a.check_out, a.note = row.status, row.check_in, row.check_out, clean(row.note)
        a.user_name = who(person)
    db.commit()
    return day_sheet(data.day, person, db)


@router.get("/month")
def month_summary(month: str | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Per employee: days present, late, half days, absent, on leave, for one month (YYYY-MM)."""
    try:
        first = date.fromisoformat(f"{month}-01") if month else today().replace(day=1)
    except ValueError:
        raise problem(422, "bad_month", "month")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    business = db.get(Business, person.org_id)
    holidays = holidays_between(db, person, first, last)
    workdays = [first + timedelta(days=i) for i in range((last - first).days + 1)
                if (first + timedelta(days=i)).isoweekday() in business.working_days and first + timedelta(days=i) not in holidays]
    marks: dict = {}
    for a in db.scalars(select(Attendance).where(Attendance.org_id == person.org_id, Attendance.day >= first,
                                                 Attendance.day <= last)):
        marks.setdefault(a.employee_id, []).append(a.status)
    from ..models import LeaveRequest
    leave_days: dict = {}
    for r in db.scalars(select(LeaveRequest).where(LeaveRequest.org_id == person.org_id, LeaveRequest.status == "approved",
                                                   LeaveRequest.start_date <= last, LeaveRequest.end_date >= first)):
        leave_days[r.employee_id] = leave_days.get(r.employee_id, 0) + sum(
            1 for d in workdays if r.start_date <= d <= r.end_date)
    out = []
    for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.hire_date <= last,
                                               or_(Employee.left_on.is_(None), Employee.left_on >= first))
                        .order_by(Employee.first_name, Employee.last_name)):
        statuses = marks.get(e.id, [])
        out.append({"employee_id": str(e.id), "code": e.code, "name": e.full_name,
                    **{s: statuses.count(s) for s in ("present", "late", "half_day", "absent", "off")},
                    "on_leave": leave_days.get(e.id, 0)})
    return {"month": first.strftime("%Y-%m"), "working_days": len(workdays), "rows": out}
