"""/api/marks: mark sheets, results and transcripts.

- The registrar's office (Campus managers) says who teaches each module in a period.
- A lecturer sees the modules they teach and the students registered for them, types each assessment part,
  and submits the sheet. The registrar's office approves it (or returns it with a note), then publishes it.
  Only published marks count. A published sheet can be reopened, with a reason.
- Transcripts are issued from published results, kept as issued, and can be checked online with their code
  (/api/public/verify/<code>, on the university's own address).
"""

import secrets
import uuid
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import results
from ..auth import Person, current_person, manager
from ..models import Business, Mark, MarkSheet, Module, Period, Registration, Student, Teaching, Transcript, utcnow
from .api import clean, problem, tenant_db, who
from .apply import public_db

router = APIRouter(prefix="/api/marks")
public = APIRouter(prefix="/api/public")
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I


def _get(db: Session, person: Person, model, item_id: uuid.UUID):
    item = db.get(model, item_id)
    if item is None or item.org_id != person.org_id:
        raise problem(404, "not_found")
    return item


def teaches(db: Session, person: Person, period_id: uuid.UUID, module_id: uuid.UUID) -> bool:
    return db.scalar(select(Teaching.id).where(Teaching.period_id == period_id, Teaching.module_id == module_id,
                                               Teaching.lecturer_email == person.email.lower()).limit(1)) is not None


def _allowed(db: Session, person: Person, period_id: uuid.UUID, module_id: uuid.UUID) -> None:
    if not person.can_manage and not teaches(db, person, period_id, module_id):
        raise problem(404, "not_found")  # not their module: as if it did not exist


def class_list(db: Session, period_id: uuid.UUID, module_id: uuid.UUID) -> list[Student]:
    return list(db.scalars(select(Student).join(Registration, Registration.student_id == Student.id).where(
        Registration.period_id == period_id, Registration.status == "registered",
        Registration.modules.contains([str(module_id)])).order_by(Student.last_name, Student.first_name)))


def sheet_status(db: Session, period_id: uuid.UUID, module_id: uuid.UUID) -> MarkSheet | None:
    return db.scalar(select(MarkSheet).where(MarkSheet.period_id == period_id, MarkSheet.module_id == module_id))


def sheet_meta(s: MarkSheet | None) -> dict:
    if s is None:
        return {"id": None, "status": "draft", "note": None}
    return {"id": str(s.id), "status": s.status, "note": s.note, "submitted_by": s.submitted_by,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None, "approved_by": s.approved_by,
            "published_by": s.published_by, "published_at": s.published_at.isoformat() if s.published_at else None}


# ---------- who teaches what ----------

@router.get("/mine")
def my_modules(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The modules the signed-in lecturer teaches, latest periods first, with their sheets' state."""
    out = []
    for t in db.scalars(select(Teaching).join(Period, Period.id == Teaching.period_id)
                        .where(Teaching.lecturer_email == person.email.lower()).order_by(Period.starts_on.desc())):
        s = sheet_status(db, t.period_id, t.module_id)
        out.append({"period_id": str(t.period_id), "period": t.period.name, "year": t.period.year.name,
                    "module_id": str(t.module_id), "code": t.module.code, "title": t.module.title,
                    "students": len(class_list(db, t.period_id, t.module_id)), "status": sheet_meta(s)["status"]})
    return out


@router.get("/{period_id}/sheets")
def period_sheets(period_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Every module taught in the period (registered students or a lecturer), with lecturers and sheet state."""
    period = _get(db, person, Period, period_id)
    module_ids: set[uuid.UUID] = set()
    for modules in db.scalars(select(Registration.modules).where(Registration.period_id == period.id,
                                                                 Registration.status == "registered")):
        module_ids |= {uuid.UUID(m) for m in modules}
    teaching = list(db.scalars(select(Teaching).where(Teaching.period_id == period.id)))
    module_ids |= {t.module_id for t in teaching}
    out = []
    for m in db.scalars(select(Module).where(Module.id.in_(module_ids)).order_by(Module.code)) if module_ids else []:
        s = sheet_status(db, period.id, m.id)
        entered = db.scalar(select(func.count()).select_from(Mark).where(Mark.sheet_id == s.id, or_done())) if s else 0
        out.append({"module_id": str(m.id), "code": m.code, "title": m.title, "credits": m.credits,
                    "lecturers": [{"id": str(t.id), "email": t.lecturer_email, "name": t.lecturer_name}
                                  for t in teaching if t.module_id == m.id],
                    "students": len(class_list(db, period.id, m.id)), "entered": entered, **{"sheet": sheet_meta(s)}})
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name}, "modules": out}


def or_done():
    from sqlalchemy import or_
    return or_(Mark.total.is_not(None), Mark.absent.is_(True))


class TeachingIn(BaseModel):
    module_id: uuid.UUID
    lecturer_email: EmailStr
    lecturer_name: str = Field(min_length=1, max_length=120)


@router.post("/{period_id}/teaching", status_code=201)
def assign(period_id: uuid.UUID, data: TeachingIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    period = _get(db, person, Period, period_id)
    _get(db, person, Module, data.module_id)
    email = str(data.lecturer_email).lower()
    if db.scalar(select(Teaching.id).where(Teaching.period_id == period.id, Teaching.module_id == data.module_id,
                                           Teaching.lecturer_email == email)):
        raise problem(409, "already_exists", "lecturer_email")
    db.add(Teaching(org_id=person.org_id, period_id=period.id, module_id=data.module_id, lecturer_email=email,
                    lecturer_name=clean(data.lecturer_name)))
    db.commit()
    return period_sheets(period.id, person, db)


@router.delete("/teaching/{teaching_id}")
def unassign(teaching_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    t = _get(db, person, Teaching, teaching_id)
    period_id = t.period_id
    db.delete(t)
    db.commit()
    return period_sheets(period_id, person, db)


# ---------- a mark sheet ----------

def sheet_out(db: Session, person: Person, period: Period, module: Module) -> dict:
    s = sheet_status(db, period.id, module.id)
    marks = {m.student_id: m for m in db.scalars(select(Mark).where(Mark.sheet_id == s.id))} if s else {}
    rows = []
    for st in class_list(db, period.id, module.id):
        m = marks.get(st.id)
        rows.append({"student_id": str(st.id), "reg_number": st.reg_number, "name": st.full_name,
                     "parts": m.parts if m else {}, "absent": m.absent if m else False,
                     "mark": f"{m.total}" if m and m.total is not None else None, "grade": m.grade if m else None,
                     "passed": m.passed if m else None})
    editable = (s is None or s.status == "draft") or (person.can_manage and s.status == "submitted")
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name},
            "module": {"id": str(module.id), "code": module.code, "title": module.title, "credits": module.credits},
            "parts": s.parts if s else module.assessment, "sheet": sheet_meta(s), "editable": editable,
            "can_manage": person.can_manage, "students": rows}


@router.get("/{period_id}/modules/{module_id}")
def get_sheet(period_id: uuid.UUID, module_id: uuid.UUID, person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module.id)
    return sheet_out(db, person, period, module)


class MarkIn(BaseModel):
    student_id: uuid.UUID
    parts: dict[str, float | None] = Field(default_factory=dict)
    absent: bool = False


class SheetIn(BaseModel):
    marks: list[MarkIn] = Field(max_length=2000)


def _sheet(db: Session, person: Person, period: Period, module: Module) -> MarkSheet:
    s = sheet_status(db, period.id, module.id)
    if s is None:
        s = MarkSheet(org_id=person.org_id, period_id=period.id, module_id=module.id, parts=module.assessment, status="draft")
        db.add(s)
        db.flush()
    return s


@router.put("/{period_id}/modules/{module_id}")
def save_marks(period_id: uuid.UUID, module_id: uuid.UUID, data: SheetIn, person: Person = Depends(current_person),
               db: Session = Depends(tenant_db)):
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module.id)
    s = _sheet(db, person, period, module)
    if not (s.status == "draft" or (person.can_manage and s.status == "submitted")):
        raise problem(409, "sheet_locked")
    allowed = {st.id: st for st in class_list(db, period.id, module.id)}
    names = {p["name"] for p in s.parts}
    marks = {m.student_id: m for m in db.scalars(select(Mark).where(Mark.sheet_id == s.id))}
    scales: dict = {}
    for i, row in enumerate(data.marks):
        st = allowed.get(row.student_id)
        if st is None:
            raise problem(422, "not_in_class", f"marks.{i}")
        parts = {}
        for name, value in row.parts.items():
            if name not in names:
                raise problem(422, "unknown_part", f"marks.{i}")
            if value is None:
                continue
            try:
                d = Decimal(str(value))
            except InvalidOperation:
                raise problem(422, "mark_invalid", f"marks.{i}") from None
            if not (0 <= d <= 100) or d != d.quantize(Decimal("0.1")):
                raise problem(422, "mark_invalid", f"marks.{i}")
            parts[name] = float(d)
        m = marks.get(st.id)
        if m is None:
            m = Mark(org_id=person.org_id, sheet_id=s.id, student_id=st.id)
            db.add(m)
            marks[st.id] = m
        m.parts, m.absent, m.updated_by = parts, row.absent, who(person)
        if st.programme_id not in scales:
            scales[st.programme_id] = results.scale_for(db, st.programme)
        results.work_out(m, s.parts, scales[st.programme_id])
    s.updated_at = utcnow()
    db.commit()
    return sheet_out(db, person, period, module)


def _transition(db: Session, person: Person, period_id: uuid.UUID, module_id: uuid.UUID, frm: tuple, to: str,
                note: str | None = None) -> dict:
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module.id)
    s = _sheet(db, person, period, module)
    if s.status not in frm:
        raise problem(409, "sheet_wrong_state")
    now, name = utcnow(), who(person)
    if to == "submitted":
        students = class_list(db, period.id, module.id)
        done = {m.student_id for m in db.scalars(select(Mark).where(Mark.sheet_id == s.id, or_done()))}
        if not students or any(st.id not in done for st in students):
            raise problem(409, "marks_missing")
        s.submitted_by, s.submitted_at, s.note = name, now, None
    elif to == "approved":
        s.approved_by, s.approved_at = name, now
    elif to == "published":
        s.published_by, s.published_at = name, now
    else:  # back to draft
        s.note = note
        s.approved_by = s.approved_at = s.published_by = s.published_at = None
    s.status = to
    db.commit()
    return sheet_out(db, person, period, module)


@router.post("/{period_id}/modules/{module_id}/submit")
def submit(period_id: uuid.UUID, module_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return _transition(db, person, period_id, module_id, ("draft",), "submitted")


@router.post("/{period_id}/modules/{module_id}/approve")
def approve(period_id: uuid.UUID, module_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return _transition(db, person, period_id, module_id, ("submitted",), "approved")


@router.post("/{period_id}/modules/{module_id}/publish")
def publish(period_id: uuid.UUID, module_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return _transition(db, person, period_id, module_id, ("approved",), "published")


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/{period_id}/modules/{module_id}/return")
def send_back(period_id: uuid.UUID, module_id: uuid.UUID, data: NoteIn, person: Person = Depends(manager),
              db: Session = Depends(tenant_db)):
    """Back to the lecturer (from submitted or approved), or reopened after publishing: with a note."""
    return _transition(db, person, period_id, module_id, ("submitted", "approved", "published"), "draft", clean(data.note))


# ---------- results and transcripts ----------

def _student(db: Session, person: Person, student_id: uuid.UUID) -> Student:
    return _get(db, person, Student, student_id)


@router.get("/students/{student_id}/results")
def student_results(student_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _student(db, person, student_id)
    issued = db.scalars(select(Transcript).where(Transcript.student_id == s.id).order_by(Transcript.issued_at.desc()))
    return {"student": {"id": str(s.id), "name": s.full_name, "reg_number": s.reg_number, "programme": s.programme.name,
                        "study_year": s.study_year, "status": s.status},
            "results": results.student_results(db, s),
            "transcripts": [{"id": str(t.id), "code": t.code, "issued_at": t.issued_at.isoformat(), "issued_by": t.issued_by,
                             "revoked": t.revoked} for t in issued]}


def new_code() -> str:
    raw = "".join(secrets.choice(CODE_LETTERS) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


@router.post("/students/{student_id}/transcripts", status_code=201)
def issue_transcript(student_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _student(db, person, student_id)
    res = results.student_results(db, s)
    if not res["periods"]:
        raise problem(409, "no_results")
    b = db.get(Business, person.org_id)
    p = s.programme
    t = Transcript(org_id=person.org_id, student_id=s.id, code=new_code(), issued_by=who(person), data={
        "university": b.name, "name": s.full_name, "reg_number": s.reg_number,
        "date_of_birth": s.date_of_birth.isoformat() if s.date_of_birth else None,
        "programme": p.name, "programme_code": p.code, "level": p.level, "department": p.department.name,
        "school": p.department.school.name, "intake": s.intake, "status": s.status, "results": res,
        "signatory_name": b.signatory_name, "signatory_title": b.signatory_title})
    db.add(t)
    db.commit()
    return transcript_out(t)


def transcript_out(t: Transcript) -> dict:
    return {"id": str(t.id), "student_id": str(t.student_id), "code": t.code, "issued_at": t.issued_at.isoformat(),
            "issued_by": t.issued_by, "revoked": t.revoked, **t.data}


@router.get("/transcripts/{transcript_id}")
def get_transcript(transcript_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return transcript_out(_get(db, person, Transcript, transcript_id))


@router.post("/transcripts/{transcript_id}/revoke")
def revoke(transcript_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    t = _get(db, person, Transcript, transcript_id)
    t.revoked = True
    db.commit()
    return transcript_out(t)


@public.get("/verify/{code}")
def verify(code: str, request: Request, db: Session = Depends(public_db)):
    """Anyone given a transcript's code checks it here: who it is for, what it says, whether it still stands."""
    code = code.strip().upper()
    t = db.scalar(select(Transcript).where(Transcript.code == code)) if len(code) == 14 else None
    if t is None:
        raise problem(404, "not_found")
    d = t.data
    return {"code": t.code, "valid": not t.revoked, "issued_at": t.issued_at.isoformat(), "university": d["university"],
            "name": d["name"], "reg_number": d["reg_number"], "programme": d["programme"], "level": d["level"],
            "gpa": d["results"]["gpa"], "class": d["results"]["class"], "credits_earned": d["results"]["credits_earned"],
            "periods": [{"name": p["name"], "year": p["year"], "gpa": p["gpa"], "modules": p["modules"]}
                        for p in d["results"]["periods"]]}
