"""/api/admissions: the admissions office (Campus managers).

Intakes say when the public form is open, which programmes take applicants (and how many) and which documents
are asked for. Applications are reviewed and decided: admitted (to the first or second choice, or another
programme of the intake), waitlisted or rejected; the applicant hears by email and on their private link. Once
they accept, enrolling makes their student record with the next registration number.
"""

import re
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import accounts, admissions, fees, files
from ..auth import Person
from ..models import (APPLICATION_STATUSES, Application, ApplicationFile, Business, Intake, IntakeProgramme, Programme,
                      Student, utcnow)
from .offices import admissions_office
from .api import clean, problem, tenant_db, who
from .students import next_reg_number, student_out

router = APIRouter(prefix="/api/admissions")
KEY = re.compile(r"[^a-z0-9]+")


def _intake(db: Session, person: Person, intake_id: uuid.UUID) -> Intake:
    i = db.get(Intake, intake_id)
    if i is None or i.org_id != person.org_id:
        raise problem(404, "not_found")
    return i


def _application(db: Session, person: Person, application_id: uuid.UUID) -> Application:
    a = db.get(Application, application_id)
    if a is None or a.org_id != person.org_id:
        raise problem(404, "not_found")
    return a


# ---------- intakes ----------

class Requirement(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    required: bool = True
    key: str | None = Field(default=None, max_length=40)


class OfferIn(BaseModel):
    programme_id: uuid.UUID
    places: int | None = Field(default=None, ge=0, le=100_000)


class IntakeIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    opens_on: date
    closes_on: date
    classes_start_on: date | None = None
    is_published: bool = False
    instructions: str | None = Field(default=None, max_length=4000)
    letter_note: str | None = Field(default=None, max_length=4000)
    requirements: list[Requirement] = Field(default_factory=list, max_length=12)
    programmes: list[OfferIn] = Field(default_factory=list, max_length=200)
    application_fee: str | None = Field(default=None, max_length=20)  # None or "0": free


def intake_out(db: Session, i: Intake, today: date) -> dict:
    counts = dict(db.execute(select(Application.status, func.count()).where(Application.intake_id == i.id)
                             .group_by(Application.status)).all())
    return {"id": str(i.id), "name": i.name, "opens_on": i.opens_on.isoformat(), "closes_on": i.closes_on.isoformat(),
            "classes_start_on": i.classes_start_on.isoformat() if i.classes_start_on else None,
            "is_published": i.is_published, "is_open": admissions.is_open(i, today), "instructions": i.instructions,
            "letter_note": i.letter_note, "requirements": i.requirements,
            "application_fee": fees.text(i.application_fee) if i.application_fee else None,
            "programmes": [{"programme_id": str(o.programme_id), "code": o.programme.code, "name": o.programme.name,
                            "places": o.places, "taken": admissions.taken(db, i.id, o.programme_id)} for o in i.programmes],
            "applications": sum(counts.values()), "by_status": counts}


def _apply_intake(db: Session, person: Person, i: Intake, data: IntakeIn) -> None:
    if data.closes_on < data.opens_on:
        raise problem(422, "closes_before_opens", "closes_on")
    if len({o.programme_id for o in data.programmes}) != len(data.programmes):
        raise problem(422, "programme_twice", "programmes")
    for o in data.programmes:
        p = db.get(Programme, o.programme_id)
        if p is None or p.org_id != person.org_id:
            raise problem(404, "not_found", "programmes")
    if data.is_published and not data.programmes:
        raise problem(422, "no_programmes", "programmes")
    requirements, seen = [], set()
    for r in data.requirements:
        key = (r.key or KEY.sub("-", r.name.lower()).strip("-") or "document")[:40]
        while key in seen:
            key = f"{key[:36]}-{len(seen)}"
        seen.add(key)
        requirements.append({"key": key, "name": clean(r.name), "required": r.required})
    i.name, i.opens_on, i.closes_on, i.classes_start_on = clean(data.name), data.opens_on, data.closes_on, data.classes_start_on
    i.is_published, i.requirements = data.is_published, requirements
    i.instructions = (data.instructions or "").strip() or None
    i.letter_note = (data.letter_note or "").strip() or None
    fee = None
    if data.application_fee and data.application_fee.strip() not in ("", "0"):
        try:
            fee = fees.money(data.application_fee)
        except fees.Invalid as exc:
            raise problem(422, str(exc), "application_fee") from None
    i.application_fee = fee
    wanted = {o.programme_id: o.places for o in data.programmes}
    for old in list(i.programmes):
        if old.programme_id not in wanted:
            if i.id and db.scalar(select(Application.id).where(Application.intake_id == i.id, or_(
                    Application.first_choice_id == old.programme_id, Application.second_choice_id == old.programme_id)).limit(1)):
                raise problem(409, "programme_has_applicants", "programmes")
            i.programmes.remove(old)
    have = {o.programme_id: o for o in i.programmes}
    for pid, places in wanted.items():
        if pid in have:
            have[pid].places = places
        else:
            i.programmes.append(IntakeProgramme(org_id=person.org_id, programme_id=pid, places=places))


@router.get("/intakes")
def list_intakes(person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    today = admissions.today_of(db.get(Business, person.org_id))
    return [intake_out(db, i, today) for i in db.scalars(select(Intake).where(Intake.org_id == person.org_id)
                                                         .order_by(Intake.opens_on.desc()))]


def _save(db: Session) -> None:
    from sqlalchemy.exc import IntegrityError
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_exists", "name") from None


@router.post("/intakes", status_code=201)
def create_intake(data: IntakeIn, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    i = Intake(org_id=person.org_id, requirements=[])
    i.programmes = []
    _apply_intake(db, person, i, data)
    db.add(i)
    _save(db)
    return intake_out(db, i, admissions.today_of(db.get(Business, person.org_id)))


@router.put("/intakes/{intake_id}")
def update_intake(intake_id: uuid.UUID, data: IntakeIn, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    i = _intake(db, person, intake_id)
    _apply_intake(db, person, i, data)
    _save(db)
    return intake_out(db, i, admissions.today_of(db.get(Business, person.org_id)))


# ---------- applications ----------

def application_out(db: Session, a: Application, full: bool = False) -> dict:
    out = {"id": str(a.id), "number": a.number, "name": a.full_name, "email": a.email, "phone": a.phone,
           "intake_id": str(a.intake_id), "intake": a.intake.name, "status": a.status,
           "first_choice": admissions.programme_brief(a.first_choice),
           "second_choice": admissions.programme_brief(a.second_choice),
           "admitted_programme": admissions.programme_brief(a.admitted_programme),
           "submitted_at": a.created_at.isoformat(), "student_id": str(a.student_id) if a.student_id else None,
           "fee": fees.text(a.fee) if a.fee else None, "fee_status": a.fee_status,
           "currency": db.get(Business, a.org_id).currency if a.fee else None}
    if full:
        out.update({"fee_reference": a.fee_reference, "fee_paid_on": a.fee_paid_on.isoformat() if a.fee_paid_on else None,
                    "fee_handled_by": a.fee_handled_by})
        out.update({
            "first_name": a.first_name, "last_name": a.last_name, "other_names": a.other_names, "gender": a.gender,
            "date_of_birth": a.date_of_birth.isoformat() if a.date_of_birth else None, "national_id": a.national_id,
            "nationality": a.nationality, "address": a.address, "guardian_name": a.guardian_name,
            "guardian_phone": a.guardian_phone, "previous_school": a.previous_school, "qualification": a.qualification,
            "results": a.results, "sponsor": a.sponsor, "locale": a.locale, "decision_note": a.decision_note,
            "staff_note": a.staff_note, "decided_by": a.decided_by,
            "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            "responded_at": a.responded_at.isoformat() if a.responded_at else None,
            "requirements": a.intake.requirements, "documents": admissions.files_of(db, a.id),
            "offers": [{"programme_id": str(o.programme_id), "code": o.programme.code, "name": o.programme.name,
                        "places": o.places, "taken": admissions.taken(db, a.intake_id, o.programme_id, a.id)}
                       for o in a.intake.programmes],
            "letter": admissions.letter(db, a)})
    return out


@router.get("/applications")
def list_applications(intake_id: uuid.UUID | None = None, status: str = "", programme_id: uuid.UUID | None = None,
                      q: str = "", page: int = 1, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    query = select(Application).where(Application.org_id == person.org_id)
    if intake_id:
        query = query.where(Application.intake_id == intake_id)
    if programme_id:
        query = query.where(or_(Application.first_choice_id == programme_id, Application.second_choice_id == programme_id,
                                Application.admitted_programme_id == programme_id))
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Application.number.ilike(like), Application.first_name.ilike(like),
                                Application.last_name.ilike(like), Application.email.ilike(like),
                                Application.phone.ilike(like), Application.national_id.ilike(like)))
    sub = query.subquery()
    counts = dict(db.execute(select(sub.c.status, func.count()).group_by(sub.c.status)).all())
    if status in APPLICATION_STATUSES:
        query = query.where(Application.status == status)
    elif status == "open":
        query = query.where(Application.status.in_(("submitted", "review")))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    size = 50
    rows = db.scalars(query.order_by(Application.created_at).offset((max(page, 1) - 1) * size).limit(size))
    return {"total": total, "page": max(page, 1), "size": size, "by_status": counts,
            "items": [application_out(db, a) for a in rows]}


@router.get("/applications/{application_id}")
def get_application(application_id: uuid.UUID, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    return application_out(db, _application(db, person, application_id), full=True)


@router.get("/applications/{application_id}/files/{file_id}")
def open_file(application_id: uuid.UUID, file_id: uuid.UUID, person: Person = Depends(admissions_office),
              db: Session = Depends(tenant_db)):
    a = _application(db, person, application_id)
    f = db.get(ApplicationFile, file_id)
    if f is None or f.application_id != a.id:
        raise problem(404, "not_found")
    return files.send(f.filename, f.content_type, f.data)


class DecisionIn(BaseModel):
    decision: Literal["review", "admit", "waitlist", "reject"]
    programme_id: uuid.UUID | None = None  # for admit: any programme of the intake (first choice when empty)
    note: str | None = Field(default=None, max_length=2000)  # shown to the applicant
    staff_note: str | None = Field(default=None, max_length=4000)


@router.post("/applications/{application_id}/decision")
def decide(application_id: uuid.UUID, data: DecisionIn, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    a = _application(db, person, application_id)
    if a.status in ("accepted", "enrolled", "withdrawn", "declined"):
        raise problem(409, "decision_closed")
    a.staff_note = (data.staff_note or "").strip() or a.staff_note
    if data.decision == "review":
        if a.status not in ("submitted", "review"):
            raise problem(409, "decision_closed")
        a.status = "review"
        db.commit()
        return application_out(db, a, full=True)
    previous = a.status
    if data.decision == "admit" and a.fee_status in ("unpaid", "reported"):
        raise problem(409, "application_fee_unpaid")
    if data.decision == "admit":
        pid = data.programme_id or a.first_choice_id
        o = admissions.offer(a.intake, pid)
        if o is None:
            raise problem(422, "programme_not_offered", "programme_id")
        if o.places is not None and admissions.taken(db, a.intake_id, pid, a.id) >= o.places:
            raise problem(409, "no_places", "programme_id")
        a.status, a.admitted_programme_id = "admitted", pid
    else:
        a.status, a.admitted_programme_id = ("waitlisted" if data.decision == "waitlist" else "rejected"), None
    a.decision_note = (data.note or "").strip() or None
    a.decided_by, a.decided_at = who(person), utcnow()
    db.flush()
    db.refresh(a)
    if a.status != previous:
        admissions.tell(db, a, a.status)
    db.commit()
    return application_out(db, a, full=True)


class FeeIn(BaseModel):
    status: Literal["paid", "waived", "unpaid"]


@router.post("/applications/{application_id}/fee")
def application_fee(application_id: uuid.UUID, data: FeeIn, person: Person = Depends(admissions_office),
                    db: Session = Depends(tenant_db)):
    """The admissions office confirms the application fee was received (after checking the bank or Mobile Money
    reference the applicant gave), waives it, or sets it back to unpaid (the reference was wrong)."""
    a = _application(db, person, application_id)
    if a.fee is None:
        raise problem(409, "no_application_fee")
    a.fee_status, a.fee_handled_by = data.status, who(person)
    if data.status == "unpaid":
        a.fee_reference, a.fee_paid_on = None, None
    db.commit()
    return application_out(db, a, full=True)


@router.post("/applications/{application_id}/enrol")
def enrol(application_id: uuid.UUID, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    """The student record for an applicant who accepted their place: year 1 of the admitted programme."""
    a = _application(db, person, application_id)
    if a.status != "accepted" or a.admitted_programme is None:
        raise problem(409, "not_accepted")
    business = db.get(Business, person.org_id)
    today = admissions.today_of(business)
    year = (a.intake.classes_start_on or a.intake.opens_on).year
    s = Student(org_id=person.org_id, reg_number=next_reg_number(db, business, a.admitted_programme, year),
                first_name=a.first_name, last_name=a.last_name, other_names=a.other_names, gender=a.gender,
                date_of_birth=a.date_of_birth, national_id=a.national_id, nationality=a.nationality, email=a.email,
                phone=a.phone, address=a.address, guardian_name=a.guardian_name, guardian_phone=a.guardian_phone,
                programme_id=a.admitted_programme_id, study_year=1, intake=a.intake.name, admitted_on=today,
                sponsor=a.sponsor, status="active", user_name=who(person))
    s.programme = a.admitted_programme
    db.add(s)
    db.flush()
    a.status, a.student_id = "enrolled", s.id
    admissions.tell(db, a, "enrolled", reg_number=s.reg_number)
    accounts.give(s)  # their own Nezal account for the student portal (they are emailed an invitation)
    db.commit()
    return {"application": application_out(db, a, full=True), "student": student_out(s)}


# ---------- settings ----------

class SettingsIn(BaseModel):
    emails_enabled: bool = True
    admissions_email: EmailStr | None = None
    signatory_name: str | None = Field(default=None, max_length=120)
    signatory_title: str | None = Field(default=None, max_length=120)


def settings_out(b: Business) -> dict:
    return {"emails_enabled": b.emails_enabled, "admissions_email": b.admissions_email,
            "signatory_name": b.signatory_name, "signatory_title": b.signatory_title, "timezone": b.timezone}


@router.get("/settings")
def get_settings_(person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    return settings_out(db.get(Business, person.org_id))


@router.put("/settings")
def save_settings(data: SettingsIn, person: Person = Depends(admissions_office), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    b.emails_enabled = data.emails_enabled
    b.admissions_email = str(data.admissions_email).lower() if data.admissions_email else None
    b.signatory_name, b.signatory_title = clean(data.signatory_name), clean(data.signatory_title)
    db.commit()
    return settings_out(b)
