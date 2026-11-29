"""/api/attendance: lecturers' class registers.

The lecturer of a module (or the registrar's office) takes the register for each class: present, late, absent or
excused for every student registered for the module. Heads and deans can read them. Each student's attendance
shows beside their marks, flagged when below the university's minimum (set in the year-end rules).
"""

import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import attendance
from ..admissions import today_of
from ..auth import Person, current_person
from ..models import AttendanceMark, AttendanceSession, Business, Module, Period
from .api import clean, problem, tenant_db, who
from .marks import _allowed, _get, registered, teaches

router = APIRouter(prefix="/api/attendance")
Status = Literal["present", "late", "absent", "excused"]


class Line(BaseModel):
    student_id: uuid.UUID
    status: Status


class SessionIn(BaseModel):
    held_on: date
    topic: str | None = Field(default=None, max_length=200)
    marks: list[Line] = Field(default_factory=list, max_length=2000)


def _can_take(db: Session, person: Person, period: Period, module: Module) -> bool:
    return person.can_manage or teaches(db, person, period.id, module.id)


def register_out(db: Session, person: Person, period: Period, module: Module) -> dict:
    sessions = list(db.scalars(select(AttendanceSession).where(AttendanceSession.period_id == period.id,
                                                              AttendanceSession.module_id == module.id)
                               .order_by(AttendanceSession.held_on.desc(), AttendanceSession.created_at.desc())))
    marks: dict[uuid.UUID, dict[str, str]] = {s.id: {} for s in sessions}
    if sessions:
        for m in db.scalars(select(AttendanceMark).where(AttendanceMark.session_id.in_([s.id for s in sessions]))):
            marks[m.session_id][str(m.student_id)] = m.status
    minimum = db.get(Business, person.org_id).min_attendance
    figures = attendance.rates(db, period.id, module.id)
    students = [{"student_id": str(st.id), "reg_number": st.reg_number, "name": st.full_name,
                 **attendance.summary(figures.get(st.id), minimum)} for st in registered(db, period.id, module.id)]
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name},
            "module": {"id": str(module.id), "code": module.code, "title": module.title},
            "min_attendance": minimum, "can_take": _can_take(db, person, period, module), "students": students,
            "sessions": [{"id": str(s.id), "held_on": s.held_on.isoformat(), "topic": s.topic, "taken_by": s.taken_by,
                          "marks": marks[s.id],
                          "present": sum(1 for v in marks[s.id].values() if v in attendance.ATTENDED),
                          "absent": sum(1 for v in marks[s.id].values() if v == "absent")} for s in sessions]}


def _open(db: Session, person: Person, period_id: uuid.UUID, module_id: uuid.UUID) -> tuple[Period, Module]:
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module)
    return period, module


def _fill(db: Session, person: Person, period: Period, module: Module, s: AttendanceSession, data: SessionIn) -> None:
    if data.held_on < period.starts_on or data.held_on > period.ends_on:
        raise problem(422, "outside_period", "held_on")
    if data.held_on > today_of(db.get(Business, person.org_id)):
        raise problem(422, "in_future", "held_on")
    allowed = {st.id for st in registered(db, period.id, module.id)}
    given = {}
    for i, line in enumerate(data.marks):
        if line.student_id not in allowed:
            raise problem(422, "not_in_class", f"marks.{i}")
        given[line.student_id] = line.status
    s.held_on, s.topic, s.taken_by = data.held_on, clean(data.topic), who(person)
    existing = {m.student_id: m for m in db.scalars(select(AttendanceMark).where(AttendanceMark.session_id == s.id))}
    for sid, status in given.items():
        m = existing.get(sid)
        if m is None:
            db.add(AttendanceMark(org_id=person.org_id, session_id=s.id, student_id=sid, status=status))
        else:
            m.status = status
    for sid, m in existing.items():
        if sid not in given:
            db.delete(m)


@router.get("/{period_id}/modules/{module_id}")
def get_register(period_id: uuid.UUID, module_id: uuid.UUID, person: Person = Depends(current_person),
                 db: Session = Depends(tenant_db)):
    period, module = _open(db, person, period_id, module_id)
    return register_out(db, person, period, module)


@router.post("/{period_id}/modules/{module_id}/sessions", status_code=201)
def take(period_id: uuid.UUID, module_id: uuid.UUID, data: SessionIn, person: Person = Depends(current_person),
         db: Session = Depends(tenant_db)):
    period, module = _open(db, person, period_id, module_id)
    if not _can_take(db, person, period, module):
        raise problem(403, "lecturer_only")
    s = AttendanceSession(org_id=person.org_id, period_id=period.id, module_id=module.id, held_on=data.held_on,
                          taken_by=who(person))
    db.add(s)
    db.flush()
    _fill(db, person, period, module, s, data)
    db.commit()
    return register_out(db, person, period, module)


def _session(db: Session, person: Person, period_id, module_id, session_id) -> tuple[Period, Module, AttendanceSession]:
    period, module = _open(db, person, period_id, module_id)
    if not _can_take(db, person, period, module):
        raise problem(403, "lecturer_only")
    s = db.get(AttendanceSession, session_id)
    if s is None or s.org_id != person.org_id or s.period_id != period.id or s.module_id != module.id:
        raise problem(404, "not_found")
    return period, module, s


@router.put("/{period_id}/modules/{module_id}/sessions/{session_id}")
def correct(period_id: uuid.UUID, module_id: uuid.UUID, session_id: uuid.UUID, data: SessionIn,
            person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    period, module, s = _session(db, person, period_id, module_id, session_id)
    _fill(db, person, period, module, s, data)
    db.commit()
    return register_out(db, person, period, module)


@router.delete("/{period_id}/modules/{module_id}/sessions/{session_id}")
def remove(period_id: uuid.UUID, module_id: uuid.UUID, session_id: uuid.UUID, person: Person = Depends(current_person),
           db: Session = Depends(tenant_db)):
    period, module, s = _session(db, person, period_id, module_id, session_id)
    db.delete(s)
    db.commit()
    return register_out(db, person, period, module)
