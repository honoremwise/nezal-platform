"""/api/timetable: rooms and the weekly timetable of each teaching period.

The registrar's office keeps the rooms (with how many they seat) and places each module's weekly classes: day,
start and end, room, lecturer (by default the one teaching the module) and kind (lecture, tutorial, lab).
A class is refused when, at an overlapping time on the same day of the same period:
- its room is already taken (room_busy);
- its lecturer already teaches (lecturer_busy);
- the same students already have a class: another core module of the same programme, year of study and period
  in the curriculum (students_busy). Electives may overlap: students choose among them.
A room smaller than the number of students registered for the module is accepted with a warning (room_small).
Lecturers see their own timetable; students see theirs in the portal.
"""

import uuid
from datetime import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..admissions import today_of
from ..auth import Person, current_person, manager
from ..models import Business, ClassSlot, CurriculumItem, Module, Period, Room, Teaching
from .api import clean, problem, tenant_db, who
from .marks import _get, registered

router = APIRouter(prefix="/api/timetable")
Kind = Literal["lecture", "tutorial", "lab"]
DAYS = range(1, 8)


# ---------- rooms ----------

class RoomIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=120)
    capacity: int = Field(ge=1, le=5000)
    is_active: bool = True


def room_out(r: Room) -> dict:
    return {"id": str(r.id), "code": r.code, "name": r.name, "capacity": r.capacity, "is_active": r.is_active}


@router.get("/rooms")
def list_rooms(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [room_out(r) for r in db.scalars(select(Room).where(Room.org_id == person.org_id).order_by(Room.code))]


def _save_room(db: Session, r: Room, data: RoomIn) -> dict:
    r.code, r.name, r.capacity, r.is_active = data.code.strip().upper(), clean(data.name) or data.code, data.capacity, data.is_active
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_exists", "code") from None
    db.refresh(r)
    return room_out(r)


@router.post("/rooms", status_code=201)
def add_room(data: RoomIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = Room(org_id=person.org_id)
    db.add(r)
    return _save_room(db, r, data)


@router.put("/rooms/{room_id}")
def edit_room(room_id: uuid.UUID, data: RoomIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return _save_room(db, _get(db, person, Room, room_id), data)


# ---------- classes ----------

class SlotIn(BaseModel):
    module_id: uuid.UUID
    weekday: int = Field(ge=1, le=7)
    starts_at: time
    ends_at: time
    room_id: uuid.UUID | None = None
    lecturer_email: EmailStr | None = None
    lecturer_name: str | None = Field(default=None, max_length=120)
    kind: Kind = "lecture"


def hhmm(t: time) -> str:
    return t.strftime("%H:%M")


def cohorts(db: Session, period: Period, module_id: uuid.UUID) -> set[tuple[uuid.UUID, int]]:
    """The (programme, year of study) groups that all take this module in this period (core in their curriculum)."""
    rows = db.execute(select(CurriculumItem.programme_id, CurriculumItem.study_year).where(
        CurriculumItem.module_id == module_id, CurriculumItem.period_position == period.position,
        CurriculumItem.kind == "core"))
    return {(p, y) for p, y in rows}


def slot_out(db: Session, s: ClassSlot, counts: dict | None = None) -> dict:
    if counts is not None and s.module_id not in counts:
        counts[s.module_id] = len(registered(db, s.period_id, s.module_id))
    students = counts[s.module_id] if counts is not None else len(registered(db, s.period_id, s.module_id))
    return {"id": str(s.id), "period_id": str(s.period_id),
            "module": {"id": str(s.module.id), "code": s.module.code, "title": s.module.title},
            "weekday": s.weekday, "starts_at": hhmm(s.starts_at), "ends_at": hhmm(s.ends_at),
            "room": room_out(s.room) if s.room else None, "lecturer_email": s.lecturer_email,
            "lecturer_name": s.lecturer_name, "kind": s.kind, "students": students,
            "room_small": bool(s.room and students > s.room.capacity)}


def _clash(code: str, other: ClassSlot) -> HTTPException:
    return HTTPException(status_code=409, detail={
        "code": code, "with": f"{other.module.code} {hhmm(other.starts_at)}–{hhmm(other.ends_at)}"})


def _check(db: Session, period: Period, slot: ClassSlot) -> None:
    others = db.scalars(select(ClassSlot).where(
        ClassSlot.period_id == period.id, ClassSlot.weekday == slot.weekday, ClassSlot.id != slot.id,
        ClassSlot.starts_at < slot.ends_at, ClassSlot.ends_at > slot.starts_at)).all()
    mine = cohorts(db, period, slot.module_id)
    for o in others:
        if slot.room_id and o.room_id == slot.room_id:
            raise _clash("room_busy", o)
        if slot.lecturer_email and o.lecturer_email == slot.lecturer_email:
            raise _clash("lecturer_busy", o)
        if o.module_id == slot.module_id or mine & cohorts(db, period, o.module_id):
            raise _clash("students_busy", o)


def _fill(db: Session, person: Person, period: Period, s: ClassSlot, data: SlotIn) -> None:
    if data.ends_at <= data.starts_at:
        raise problem(422, "ends_before_start", "ends_at")
    module = _get(db, person, Module, data.module_id)
    room = _get(db, person, Room, data.room_id) if data.room_id else None
    if room is not None and not room.is_active and room.id != s.room_id:
        raise problem(422, "room_closed", "room_id")
    email, name = (str(data.lecturer_email).lower(), clean(data.lecturer_name)) if data.lecturer_email else (None, None)
    if email is None:  # the lecturer the registrar's office named for the module, if any
        t = db.scalar(select(Teaching).where(Teaching.period_id == period.id, Teaching.module_id == module.id).limit(1))
        if t is not None:
            email, name = t.lecturer_email, t.lecturer_name
    s.module_id, s.module, s.weekday, s.starts_at, s.ends_at = module.id, module, data.weekday, data.starts_at, data.ends_at
    s.room_id, s.room, s.lecturer_email, s.lecturer_name, s.kind = (room.id if room else None), room, email, name or email, data.kind
    s.user_name = who(person)
    _check(db, period, s)


@router.get("/{period_id}")
def timetable(period_id: uuid.UUID, programme_id: uuid.UUID | None = None, study_year: int | None = None,
              room_id: uuid.UUID | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """A period's classes, all of them or those of one programme and year (its curriculum's modules) or one room."""
    period = _get(db, person, Period, period_id)
    query = select(ClassSlot).where(ClassSlot.period_id == period.id)
    if room_id:
        query = query.where(ClassSlot.room_id == room_id)
    if programme_id:
        items = select(CurriculumItem.module_id).where(CurriculumItem.programme_id == programme_id,
                                                       CurriculumItem.period_position == period.position)
        if study_year:
            items = items.where(CurriculumItem.study_year == study_year)
        query = query.where(ClassSlot.module_id.in_(items))
    counts: dict = {}
    slots = db.scalars(query.order_by(ClassSlot.weekday, ClassSlot.starts_at)).all()
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name},
            "can_edit": person.can_manage, "classes": [slot_out(db, s, counts) for s in slots]}


@router.post("/{period_id}/classes", status_code=201)
def add_class(period_id: uuid.UUID, data: SlotIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    period = _get(db, person, Period, period_id)
    s = ClassSlot(org_id=person.org_id, period_id=period.id)
    _fill(db, person, period, s, data)
    db.add(s)
    db.commit()
    db.refresh(s)
    return slot_out(db, s)


@router.put("/classes/{slot_id}")
def edit_class(slot_id: uuid.UUID, data: SlotIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, ClassSlot, slot_id)
    period = db.get(Period, s.period_id)
    with db.no_autoflush:
        _fill(db, person, period, s, data)
    db.commit()
    db.refresh(s)
    return slot_out(db, s)


@router.delete("/classes/{slot_id}", status_code=204)
def remove_class(slot_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    db.delete(_get(db, person, ClassSlot, slot_id))
    db.commit()


def week(db: Session, slots) -> list[dict]:
    """Classes grouped by teaching period, for a lecturer's or a student's own timetable."""
    periods: dict[uuid.UUID, dict] = {}
    counts: dict = {}
    for s in slots:
        if s.period_id not in periods:
            p = db.get(Period, s.period_id)
            periods[s.period_id] = {"period": {"id": str(p.id), "name": p.name, "year": p.year.name,
                                               "starts_on": p.starts_on.isoformat(), "ends_on": p.ends_on.isoformat()},
                                    "classes": []}
        periods[s.period_id]["classes"].append(slot_out(db, s, counts))
    return list(periods.values())


@router.get("/mine/week")
def my_timetable(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The signed-in lecturer's classes in teaching periods that have not ended."""
    today = today_of(db.get(Business, person.org_id))
    slots = db.scalars(select(ClassSlot).join(Period, Period.id == ClassSlot.period_id).where(
        ClassSlot.lecturer_email == person.email.lower(), Period.ends_on >= today)
        .order_by(Period.starts_on, ClassSlot.weekday, ClassSlot.starts_at)).all()
    return week(db, slots)
