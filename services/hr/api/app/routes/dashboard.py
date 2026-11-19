"""/api/dashboard: the business's people at a glance, for owners and administrators."""

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import extract, func, or_, select
from sqlalchemy.orm import Session

from ..auth import Person, manager
from ..models import Review, ReviewCycle, Applicant, Attendance, Contract, Department, Employee, Job, LeaveRequest, Task, monthly_salary
from .api import tenant_db, today
from ..payroll import COUNTRIES
from .employees import current_contract, pay_group_of
from .growth import expiring
from .leave import holidays_between, on_leave

router = APIRouter(prefix="/api")


@router.get("/dashboard")
def dashboard(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    org, now = person.org_id, today()
    soon = now + timedelta(days=30)
    active = db.scalars(select(Employee).where(Employee.org_id == org, Employee.status == "active")).all()
    by_department: dict = {}
    for e in active:
        key = e.department.name if e.department else None
        by_department[key] = by_department.get(key, 0) + 1

    payroll, without_contract, by_currency = 0, [], {}
    for e in active:
        c = current_contract(db, e.id)
        if c is None:
            without_contract.append({"id": str(e.id), "name": e.full_name})
            continue
        if c.kind == "consultant":
            continue  # not payroll
        group = pay_group_of(db, e)
        country = group.country if group else "RW"
        # Hourly pay: the contract's weekly hours, a month's worth.
        monthly = monthly_salary(c) if c.pay_basis == "salary" else round((c.hourly_rate or 0) * c.hours_per_week * 52 / 12)
        currency = COUNTRIES[country]["currency"]
        by_currency.setdefault(currency, {"currency": currency, "decimals": COUNTRIES[country]["decimals"], "amount": 0})
        by_currency[currency]["amount"] += monthly
        if currency == "RWF":
            payroll += monthly

    ending = db.execute(select(Contract, Employee).join(Employee, Employee.id == Contract.employee_id).where(
        Contract.org_id == org, Employee.status == "active", Contract.end_date >= now, Contract.end_date <= soon)
        .order_by(Contract.end_date)).all()
    probation = db.execute(select(Contract, Employee).join(Employee, Employee.id == Contract.employee_id).where(
        Contract.org_id == org, Employee.status == "active", Contract.probation_end >= now,
        Contract.probation_end <= soon).order_by(Contract.probation_end)).all()
    leave_today = on_leave(db, person, now)
    names = {e.id: e.full_name for e in active}
    birthdays = sorted(({"id": str(e.id), "name": e.full_name, "day": e.date_of_birth.day}
                        for e in active if e.date_of_birth and e.date_of_birth.month == now.month), key=lambda b: b["day"])
    marked = dict(db.execute(select(Attendance.status, func.count()).where(
        Attendance.org_id == org, Attendance.day == now).group_by(Attendance.status)).all())
    hires = sum(1 for e in active if e.hire_date.year == now.year and e.hire_date.month == now.month)
    left = db.scalar(select(func.count()).select_from(Employee).where(
        Employee.org_id == org, Employee.status == "left", extract("year", Employee.left_on) == now.year,
        extract("month", Employee.left_on) == now.month))
    return {
        "today": now.isoformat(), "holiday": holidays_between(db, person, now, now).get(now),
        "headcount": len(active), "hired_this_month": hires, "left_this_month": int(left or 0),
        "by_department": [{"department": k, "employees": v} for k, v in sorted(by_department.items(), key=lambda x: -x[1])],
        "monthly_payroll": payroll,
        "payroll_by_currency": sorted(by_currency.values(), key=lambda x: x["currency"] != "RWF"),
        "without_contract": without_contract,
        "pending_leave": int(db.scalar(select(func.count()).select_from(LeaveRequest).where(
            LeaveRequest.org_id == org, LeaveRequest.status == "pending")) or 0),
        "on_leave_today": [{"id": str(k), "name": names.get(k, "?"), "leave_type": v} for k, v in leave_today.items()],
        "contracts_ending": [{"employee_id": str(e.id), "name": e.full_name, "end_date": c.end_date.isoformat(),
                              "kind": c.kind} for c, e in ending],
        "probation_ending": [{"employee_id": str(e.id), "name": e.full_name, "probation_end": c.probation_end.isoformat()}
                             for c, e in probation],
        "birthdays": birthdays,
        "attendance_today": {s: int(n) for s, n in marked.items()},
        "anniversaries": sorted(({"id": str(e.id), "name": e.full_name, "day": e.hire_date.day,
                                  "years": now.year - e.hire_date.year}
                                 for e in active if e.hire_date.month == now.month and e.hire_date.year < now.year),
                                key=lambda a: a["day"]),
        "overdue_tasks": int(db.scalar(select(func.count()).select_from(Task).where(
            Task.org_id == org, Task.done_at.is_(None), Task.due_date < now)) or 0),
        "expiring_trainings": len(expiring(person, db)),
        "pending_reviews": int(db.scalar(select(func.count()).select_from(Review).join(ReviewCycle).where(
            Review.org_id == org, ReviewCycle.status == "open", Review.manager_done_at.is_(None))) or 0),
        "open_jobs": int(db.scalar(select(func.count()).select_from(Job).where(Job.org_id == org, Job.status == "open")) or 0),
        "new_applicants": int(db.scalar(select(func.count()).select_from(Applicant).where(
            Applicant.org_id == org, Applicant.stage == "new")) or 0),
        "open_tasks": int(db.scalar(select(func.count()).select_from(Task).where(
            Task.org_id == org, Task.done_at.is_(None))) or 0),
        "departments": int(db.scalar(select(func.count()).select_from(Department).where(Department.org_id == org)) or 0),
    }
