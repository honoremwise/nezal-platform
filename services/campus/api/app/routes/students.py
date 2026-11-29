"""/api/students: student records, kept by the registrar's office (Campus managers).

Registration numbers follow the university's format ({year}, {seq}, {programme}), given once and never reused.
Existing students come in from a spreadsheet saved as CSV: every row is checked first and nothing is saved
unless all rows are right (or "check only" is asked).
"""

import csv
import io
import re
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, EmailStr, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import accounts
from ..auth import Person, manager
from ..models import SPONSORS, STUDENT_STATUSES, Business, Programme, Student
from .offices import any_office
from .api import clean, problem, tenant_db, who

router = APIRouter(prefix="/api/students")

FORMAT_FIELDS = re.compile(r"\{(year|seq|programme)(:[^}]*)?\}")


class StudentIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    other_names: str | None = Field(default=None, max_length=80)
    gender: Literal["female", "male", "other"] | None = None
    date_of_birth: date | None = None
    national_id: str | None = Field(default=None, max_length=40)
    nationality: str | None = Field(default=None, max_length=60)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=300)
    guardian_name: str | None = Field(default=None, max_length=120)
    guardian_phone: str | None = Field(default=None, max_length=32)
    programme_id: uuid.UUID
    study_year: int = Field(default=1, ge=1, le=10)
    intake: str | None = Field(default=None, max_length=40)
    admitted_on: date | None = None
    sponsor: Literal[SPONSORS] = "self"  # type: ignore[valid-type]
    status: Literal[STUDENT_STATUSES] = "active"  # type: ignore[valid-type]
    reg_number: str | None = Field(default=None, max_length=40)  # empty: the next number in the university's format


def student_out(s: Student) -> dict:
    return {"id": str(s.id), "reg_number": s.reg_number, "first_name": s.first_name, "last_name": s.last_name,
            "other_names": s.other_names, "full_name": s.full_name, "gender": s.gender,
            "date_of_birth": s.date_of_birth.isoformat() if s.date_of_birth else None, "national_id": s.national_id,
            "nationality": s.nationality, "email": s.email, "phone": s.phone, "address": s.address,
            "guardian_name": s.guardian_name, "guardian_phone": s.guardian_phone, "programme_id": str(s.programme_id),
            "programme": s.programme.name, "programme_code": s.programme.code, "study_year": s.study_year,
            "intake": s.intake, "admitted_on": s.admitted_on.isoformat() if s.admitted_on else None,
            "sponsor": s.sponsor, "status": s.status, "updated_at": s.updated_at.isoformat(), "updated_by": s.user_name,
            "account_status": s.account_status}


def next_reg_number(db: Session, business: Business, programme: Programme, year: int, avoid: set[str] | None = None) -> str:
    """The next registration number in the university's format; skips any number already taken (or in avoid:
    numbers typed further down the same import, not saved yet)."""
    while True:
        business.student_seq += 1
        number = business.reg_number_format.format(year=year, seq=business.student_seq, programme=programme.code)[:40]
        if avoid is not None and number in avoid:
            continue
        if not db.scalar(select(Student.id).where(Student.org_id == business.id, Student.reg_number == number)):
            if avoid is not None:
                avoid.add(number)
            return number


def _programme(db: Session, person: Person, programme_id: uuid.UUID) -> Programme:
    p = db.get(Programme, programme_id)
    if p is None or p.org_id != person.org_id:
        raise problem(404, "not_found", "programme_id")
    return p


def _values(data: StudentIn) -> dict:
    return {"first_name": clean(data.first_name), "last_name": clean(data.last_name), "other_names": clean(data.other_names),
            "gender": data.gender, "date_of_birth": data.date_of_birth, "national_id": clean(data.national_id),
            "nationality": clean(data.nationality), "email": str(data.email).lower() if data.email else None,
            "phone": clean(data.phone), "address": clean(data.address), "guardian_name": clean(data.guardian_name),
            "guardian_phone": clean(data.guardian_phone), "programme_id": data.programme_id,
            "study_year": data.study_year, "intake": clean(data.intake), "admitted_on": data.admitted_on,
            "sponsor": data.sponsor, "status": data.status}


def _add(db: Session, person: Person, data: StudentIn, business: Business, avoid: set[str] | None = None) -> Student:
    programme = _programme(db, person, data.programme_id)
    if data.study_year > programme.duration_years:
        raise problem(422, "beyond_duration", "study_year")
    number = clean(data.reg_number)
    if number and db.scalar(select(Student.id).where(Student.org_id == person.org_id, Student.reg_number == number)):
        raise problem(409, "reg_number_taken", "reg_number")
    year = (data.admitted_on or date.today()).year
    s = Student(org_id=person.org_id, reg_number=number or next_reg_number(db, business, programme, year, avoid),
                user_name=who(person), **_values(data))
    s.programme = programme
    db.add(s)
    return s


@router.get("")
def list_students(q: str = "", programme_id: uuid.UUID | None = None, status: str = "active", study_year: int | None = None,
                  page: int = 1, person: Person = Depends(any_office), db: Session = Depends(tenant_db)):
    query = select(Student).where(Student.org_id == person.org_id)
    if status != "all":
        query = query.where(Student.status == status)
    if programme_id:
        query = query.where(Student.programme_id == programme_id)
    if study_year:
        query = query.where(Student.study_year == study_year)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Student.reg_number.ilike(like), Student.first_name.ilike(like), Student.last_name.ilike(like),
                                Student.email.ilike(like), Student.national_id.ilike(like), Student.phone.ilike(like)))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    size = 50
    rows = db.scalars(query.order_by(Student.last_name, Student.first_name).offset((max(page, 1) - 1) * size).limit(size))
    return {"total": total, "page": max(page, 1), "size": size, "items": [student_out(s) for s in rows]}


@router.post("", status_code=201)
def create_student(data: StudentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _add(db, person, data, db.get(Business, person.org_id))
    db.commit()
    return student_out(s)


# ---------- the registration number format ----------

class FormatIn(BaseModel):
    reg_number_format: str = Field(min_length=3, max_length=60)


def _check_format(text: str) -> str:
    text = text.strip()
    if "{seq" not in text:
        raise problem(422, "format_needs_seq", "reg_number_format")
    leftover = FORMAT_FIELDS.sub("", text)
    if "{" in leftover or "}" in leftover:
        raise problem(422, "format_unknown_field", "reg_number_format")
    try:
        text.format(year=2026, seq=1, programme="BIT")
    except (ValueError, KeyError, IndexError):
        raise problem(422, "format_invalid", "reg_number_format") from None
    return text


@router.get("/settings/numbers")
def number_settings(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    return {"reg_number_format": b.reg_number_format,
            "example": b.reg_number_format.format(year=date.today().year, seq=b.student_seq + 1, programme="BIT")}


@router.put("/settings/numbers")
def save_number_settings(data: FormatIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    b.reg_number_format = _check_format(data.reg_number_format)
    db.commit()
    return number_settings(person, db)


# ---------- one student (after the fixed paths above, which /{student_id} would otherwise catch) ----------

@router.get("/{student_id}")
def get_student(student_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = db.get(Student, student_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    return student_out(s)


@router.put("/{student_id}")
def update_student(student_id: uuid.UUID, data: StudentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = db.get(Student, student_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    programme = _programme(db, person, data.programme_id)
    if data.study_year > programme.duration_years:
        raise problem(422, "beyond_duration", "study_year")
    number = clean(data.reg_number)
    if number and number != s.reg_number:
        if db.scalar(select(Student.id).where(Student.org_id == person.org_id, Student.reg_number == number)):
            raise problem(409, "reg_number_taken", "reg_number")
        s.reg_number = number
    left = data.status == "withdrawn" and s.status != "withdrawn"
    for key, value in _values(data).items():
        setattr(s, key, value)
    s.programme, s.user_name = programme, who(person)
    if left:
        accounts.remove(s)  # no more access to the student portal
    db.commit()
    return student_out(s)


# ---------- each student's own Nezal account ----------

class PortalIn(BaseModel):
    portal_enabled: bool = True
    self_registration: bool = False


@router.get("/settings/portal")
def portal_settings(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    with_account = db.scalar(select(func.count()).select_from(Student).where(Student.account_status.is_not(None)))
    without = db.scalar(select(func.count()).select_from(Student).where(
        Student.status == "active", Student.email.is_not(None), Student.account_status.is_(None)))
    no_email = db.scalar(select(func.count()).select_from(Student).where(Student.status == "active", Student.email.is_(None)))
    return {"portal_enabled": b.portal_enabled, "self_registration": b.self_registration, "accounts": with_account,
            "without_account": without, "without_email": no_email, "accounts_available": accounts.available()}


@router.put("/settings/portal")
def save_portal_settings(data: PortalIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    b.portal_enabled, b.self_registration = data.portal_enabled, data.self_registration
    db.commit()
    return portal_settings(person, db)


@router.post("/{student_id}/account")
def give_account(student_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Invite the student to their own Nezal account (or give access to the one they have)."""
    s = db.get(Student, student_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    if not s.email:
        raise problem(422, "email_needed", "email")
    if s.status == "withdrawn":
        raise problem(409, "student_not_active")
    if not accounts.available() or accounts.give(s) is None:
        raise problem(503, "accounts_unavailable")
    db.commit()
    return student_out(s)


@router.post("/accounts/all")
def give_accounts(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Accounts for every active student with an email and no account yet (up to 300 at a time)."""
    if not accounts.available():
        raise problem(503, "accounts_unavailable")
    done, failed = 0, 0
    for s in db.scalars(select(Student).where(Student.status == "active", Student.email.is_not(None),
                                              Student.account_status.is_(None)).order_by(Student.reg_number).limit(300)):
        if accounts.give(s):
            done += 1
        else:
            failed += 1
    db.commit()
    left = db.scalar(select(func.count()).select_from(Student).where(Student.status == "active", Student.email.is_not(None),
                                                                      Student.account_status.is_(None)))
    return {"done": done, "failed": failed, "left": left}


# ---------- import from a spreadsheet (CSV) ----------

COLUMNS = ("reg_number", "first_name", "last_name", "other_names", "gender", "date_of_birth", "national_id", "nationality",
           "email", "phone", "programme_code", "study_year", "intake", "admitted_on", "sponsor", "status")


@router.post("/import")
def import_students(body: bytes = Body(..., media_type="text/plain", max_length=5_000_000), check_only: bool = False,
                    person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """One student per row; the first row names the columns (see COLUMNS; programme_code, first_name and last_name
    are needed). Returns the problems per row; saves only when there are none and check_only is false."""
    try:
        csv_text = body.decode("utf-8-sig")  # Excel's "CSV UTF-8" starts with a byte-order mark
    except UnicodeDecodeError:
        raise problem(422, "import_encoding", "csv") from None
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames or not {"first_name", "last_name", "programme_code"} <= {f.strip().lower() for f in reader.fieldnames}:
        raise problem(422, "import_columns", "csv")
    programmes = {p.code.upper(): p for p in db.scalars(select(Programme).where(Programme.org_id == person.org_id))}
    taken = set(db.scalars(select(Student.reg_number).where(Student.org_id == person.org_id)))
    business = db.get(Business, person.org_id)
    problems, ready = [], []
    for line, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        if not any(row.values()):
            continue
        programme = programmes.get(row.get("programme_code", "").upper())
        if programme is None:
            problems.append({"row": line, "field": "programme_code", "code": "unknown_programme"})
            continue
        data = {k: (row.get(k) or None) for k in COLUMNS if k != "programme_code"}
        data["programme_id"] = programme.id
        data["study_year"] = data["study_year"] or 1
        data["sponsor"] = (data["sponsor"] or "self").lower()
        data["status"] = (data["status"] or "active").lower()
        if data["gender"]:
            data["gender"] = {"f": "female", "m": "male"}.get(data["gender"].lower(), data["gender"].lower())
        try:
            student = StudentIn(**data)
        except ValidationError as exc:
            first = exc.errors()[0]
            problems.append({"row": line, "field": str(first["loc"][0]), "code": "invalid"})
            continue
        if student.study_year > programme.duration_years:
            problems.append({"row": line, "field": "study_year", "code": "beyond_duration"})
            continue
        if student.reg_number:
            if student.reg_number in taken:
                problems.append({"row": line, "field": "reg_number", "code": "reg_number_taken"})
                continue
            taken.add(student.reg_number)
        ready.append(student)
    if problems or check_only:
        db.rollback()
        return {"saved": 0, "ready": len(ready), "problems": problems[:200]}
    for student in ready:
        _add(db, person, student, business, taken)
    db.commit()
    return {"saved": len(ready), "ready": len(ready), "problems": []}
