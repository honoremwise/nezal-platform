"""/api/registration: students registered for a teaching period, with their modules (the registrar's office).

A student's modules come from their programme's curriculum for their year of study and the period's position:
core modules always, electives as chosen. A student is registered only when their fees for the period's academic
year are cleared (the university's share); the registrar may register them anyway with a written reason. A whole
class (programme and year of study) can be registered at once with its core modules; those not cleared are left
out and listed.
"""

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import fees
from ..auth import Person, current_person, manager
from ..models import Business, CurriculumItem, Period, Programme, Registration, Student
from .api import clean, problem, tenant_db, who

router = APIRouter(prefix="/api/registration")


def _period(db: Session, person: Person, period_id: uuid.UUID) -> Period:
    p = db.get(Period, period_id)
    if p is None or p.org_id != person.org_id:
        raise problem(404, "not_found")
    return p


def _student(db: Session, person: Person, student_id: uuid.UUID) -> Student:
    s = db.get(Student, student_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    return s


def offered(db: Session, period: Period, programme_id: uuid.UUID, study_year: int) -> list[CurriculumItem]:
    return list(db.scalars(select(CurriculumItem).where(
        CurriculumItem.programme_id == programme_id, CurriculumItem.study_year == study_year,
        CurriculumItem.period_position == period.position)))


def clearance(db: Session, person: Person, student: Student, period: Period) -> dict:
    b = db.get(Business, person.org_id)
    return fees.account_out(fees.account(db, student.id, period.year_id), b.clearance_percent, b.currency)


def registration_out(r: Registration | None) -> dict | None:
    if r is None:
        return None
    return {"id": str(r.id), "status": r.status, "modules": r.modules, "cleared": r.cleared,
            "override_reason": r.override_reason, "user_name": r.user_name, "updated_at": r.updated_at.isoformat()}


@router.get("/{period_id}/summary")
def summary(period_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Per programme and year of study: active students, how many are registered."""
    period = _period(db, person, period_id)
    students = db.execute(select(Student.programme_id, Student.study_year, func.count()).where(Student.status == "active")
                          .group_by(Student.programme_id, Student.study_year)).all()
    registered = {(pid, y): n for pid, y, n in db.execute(
        select(Registration.programme_id, Registration.study_year, func.count()).where(
            Registration.period_id == period.id, Registration.status == "registered")
        .group_by(Registration.programme_id, Registration.study_year)).all()}
    programmes = {p.id: p for p in db.scalars(select(Programme))}
    rows = [{"programme_id": str(pid), "code": programmes[pid].code, "name": programmes[pid].name, "study_year": y,
             "students": n, "registered": registered.get((pid, y), 0)}
            for pid, y, n in students if pid in programmes]
    rows.sort(key=lambda r: (r["code"], r["study_year"]))
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name},
            "classes": rows}


@router.get("/{period_id}/students")
def class_list(period_id: uuid.UUID, programme_id: uuid.UUID, study_year: int, person: Person = Depends(manager),
               db: Session = Depends(tenant_db)):
    period = _period(db, person, period_id)
    regs = {r.student_id: r for r in db.scalars(select(Registration).where(Registration.period_id == period.id))}
    b = db.get(Business, person.org_id)
    out = []
    for s in db.scalars(select(Student).where(Student.programme_id == programme_id, Student.study_year == study_year,
                                              Student.status == "active").order_by(Student.last_name, Student.first_name)):
        acc = fees.account(db, s.id, period.year_id)
        out.append({"id": str(s.id), "reg_number": s.reg_number, "name": s.full_name, "balance": fees.text(acc["balance"]),
                    "cleared": fees.is_cleared(acc, b.clearance_percent), "registration": registration_out(regs.get(s.id))})
    return {"currency": b.currency, "students": out}


@router.get("/{period_id}/students/{student_id}")
def student_registration(period_id: uuid.UUID, student_id: uuid.UUID, person: Person = Depends(manager),
                         db: Session = Depends(tenant_db)):
    period = _period(db, person, period_id)
    s = _student(db, person, student_id)
    r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
    return {"student": {"id": str(s.id), "name": s.full_name, "reg_number": s.reg_number, "programme": s.programme.name,
                        "study_year": s.study_year, "status": s.status},
            "period": {"id": str(period.id), "name": period.name},
            "modules": [{"id": str(i.module_id), "code": i.module.code, "title": i.module.title, "credits": i.module.credits,
                         "kind": i.kind} for i in sorted(offered(db, period, s.programme_id, s.study_year),
                                                         key=lambda i: (i.kind != "core", i.module.code))],
            "account": clearance(db, person, s, period), "registration": registration_out(r)}


class RegisterIn(BaseModel):
    electives: list[uuid.UUID] = Field(default_factory=list, max_length=40)
    override_reason: str | None = Field(default=None, max_length=300)


@router.put("/{period_id}/students/{student_id}")
def register(period_id: uuid.UUID, student_id: uuid.UUID, data: RegisterIn, person: Person = Depends(manager),
             db: Session = Depends(tenant_db)):
    period = _period(db, person, period_id)
    s = _student(db, person, student_id)
    if s.status != "active":
        raise problem(409, "student_not_active")
    items = offered(db, period, s.programme_id, s.study_year)
    electives = {i.module_id for i in items if i.kind == "elective"}
    if any(e not in electives for e in data.electives):
        raise problem(422, "not_an_elective", "electives")
    acc = clearance(db, person, s, period)
    reason = clean(data.override_reason)
    if not acc["cleared"] and not reason:
        raise problem(409, "not_cleared", "override_reason")
    modules = [str(i.module_id) for i in items if i.kind == "core"] + [str(e) for e in dict.fromkeys(data.electives)]
    r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
    if r is None:
        r = Registration(org_id=person.org_id, student_id=s.id, period_id=period.id)
        db.add(r)
    r.programme_id, r.study_year, r.modules, r.status = s.programme_id, s.study_year, modules, "registered"
    r.cleared, r.override_reason, r.user_name = acc["cleared"], None if acc["cleared"] else reason, who(person)
    db.commit()
    return student_registration(period.id, s.id, person, db)


@router.post("/{period_id}/students/{student_id}/cancel")
def cancel(period_id: uuid.UUID, student_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    period = _period(db, person, period_id)
    r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == student_id))
    if r is None:
        raise problem(404, "not_found")
    r.status, r.user_name = "cancelled", who(person)
    db.commit()
    return student_registration(period.id, student_id, person, db)


class BulkIn(BaseModel):
    programme_id: uuid.UUID
    study_year: int = Field(ge=1, le=10)


@router.post("/{period_id}/bulk")
def register_class(period_id: uuid.UUID, data: BulkIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Every active student of the class who is cleared and not registered yet, with the core modules."""
    period = _period(db, person, period_id)
    b = db.get(Business, person.org_id)
    core = [str(i.module_id) for i in offered(db, period, data.programme_id, data.study_year) if i.kind == "core"]
    if not core:
        raise problem(409, "no_core_modules")
    done = set(db.scalars(select(Registration.student_id).where(Registration.period_id == period.id,
                                                                Registration.status == "registered")))
    registered, already, not_cleared = 0, 0, []
    for s in db.scalars(select(Student).where(Student.programme_id == data.programme_id, Student.study_year == data.study_year,
                                              Student.status == "active").order_by(Student.reg_number)):
        if s.id in done:
            already += 1
            continue
        if not fees.is_cleared(fees.account(db, s.id, period.year_id), b.clearance_percent):
            not_cleared.append({"id": str(s.id), "reg_number": s.reg_number, "name": s.full_name})
            continue
        r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
        if r is None:
            r = Registration(org_id=person.org_id, student_id=s.id, period_id=period.id)
            db.add(r)
        r.programme_id, r.study_year, r.modules, r.status = data.programme_id, data.study_year, core, "registered"
        r.cleared, r.override_reason, r.user_name = True, None, who(person)
        registered += 1
    db.commit()
    return {"registered": registered, "already": already, "not_cleared": not_cleared}


@router.post("/{period_id}/students/{student_id}/approve")
def approve_request(period_id: uuid.UUID, student_id: uuid.UUID, person: Person = Depends(current_person),
                    db: Session = Depends(tenant_db)):
    """A student's own registration, approved by the head of their programme's department (or the registrar's office)."""
    period = _period(db, person, period_id)
    s = _student(db, person, student_id)
    head = s.programme.department.head_email
    if not (person.can_manage or (head and head == person.email.lower())):
        raise problem(404, "not_found")
    r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
    if r is None or r.status != "requested":
        raise problem(409, "not_requested")
    r.status, r.user_name = "registered", who(person)
    db.commit()
    return {"status": r.status}


class DeclineIn(BaseModel):
    note: str = Field(min_length=1, max_length=300)


@router.post("/{period_id}/students/{student_id}/decline")
def decline_request(period_id: uuid.UUID, student_id: uuid.UUID, data: DeclineIn, person: Person = Depends(current_person),
                    db: Session = Depends(tenant_db)):
    period = _period(db, person, period_id)
    s = _student(db, person, student_id)
    head = s.programme.department.head_email
    if not (person.can_manage or (head and head == person.email.lower())):
        raise problem(404, "not_found")
    r = db.scalar(select(Registration).where(Registration.period_id == period.id, Registration.student_id == s.id))
    if r is None or r.status != "requested":
        raise problem(409, "not_requested")
    r.status, r.override_reason, r.user_name = "cancelled", clean(data.note), who(person)
    db.commit()
    return {"status": r.status}
