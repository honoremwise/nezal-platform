"""/api/marks: mark sheets, approvals, resits, results and transcripts.

- The registrar's office (Campus managers) says who teaches each module in a period, and names each department's
  head and each school's dean (by their Nezal email).
- A lecturer sees the modules they teach and the students registered for them, types each assessment part and
  submits the sheet. Then, in turn: the head of the module's department checks it, the dean of its school approves
  it, and the registrar's office publishes it. A step with nobody named is skipped; anyone at a step can send the
  sheet back to the lecturer with a note; the registrar's office can act at every step. Only published marks count.
  A published sheet can be reopened, with a reason.
- Resits: once a module's sheet is published, a resit sheet holds the students who failed it (one part, out of
  100). Its published marks replace the first ones in results. The university allows a number of resits
  (max_resits, 1 by default): once a resit is published, the next one holds those who failed that one. The
  "resit" sheet of a module is always its latest one. A resit fee, if the university sets one, is charged to each
  student of a resit when it is opened.
- Transcripts are issued from published results, kept as issued, and can be checked online with their code
  (/api/public/verify/<code>, on the university's own address).
"""

import secrets
import uuid
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import attendance, results
from ..auth import Person, current_person, manager
from ..models import (Adjustment, Business, Department, Mark, MarkSheet, Module, Period, Programme, Registration, School, Student,
                      Teaching, Transcript, utcnow)
from .api import clean, problem, tenant_db, who
from .apply import public_db

router = APIRouter(prefix="/api/marks")
public = APIRouter(prefix="/api/public")
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
RESIT_PARTS = [{"name": "Resit", "weight": 100}]
Kind = Literal["normal", "resit"]


def _get(db: Session, person: Person, model, item_id: uuid.UUID):
    item = db.get(model, item_id)
    if item is None or item.org_id != person.org_id:
        raise problem(404, "not_found")
    return item


def _email(person: Person) -> str:
    return person.email.lower()


def teaches(db: Session, person: Person, period_id: uuid.UUID, module_id: uuid.UUID) -> bool:
    return db.scalar(select(Teaching.id).where(Teaching.period_id == period_id, Teaching.module_id == module_id,
                                               Teaching.lecturer_email == _email(person)).limit(1)) is not None


def is_head(person: Person, module: Module) -> bool:
    return bool(module.department.head_email) and module.department.head_email == _email(person)


def is_dean(person: Person, module: Module) -> bool:
    school = module.department.school
    return bool(school.dean_email) and school.dean_email == _email(person)


def _allowed(db: Session, person: Person, period_id: uuid.UUID, module: Module) -> None:
    if not (person.can_manage or teaches(db, person, period_id, module.id) or is_head(person, module) or is_dean(person, module)):
        raise problem(404, "not_found")  # not their module: as if it did not exist


def registered(db: Session, period_id: uuid.UUID, module_id: uuid.UUID) -> list[Student]:
    return list(db.scalars(select(Student).join(Registration, Registration.student_id == Student.id).where(
        Registration.period_id == period_id, Registration.status == "registered",
        Registration.modules.contains([str(module_id)])).order_by(Student.last_name, Student.first_name)))


def sheet_at(db: Session, period_id: uuid.UUID, module_id: uuid.UUID, attempt: int) -> MarkSheet | None:
    """A module's sheet of one sitting: 0 the first, 1 the first resit, and so on."""
    return db.scalar(select(MarkSheet).where(MarkSheet.period_id == period_id, MarkSheet.module_id == module_id,
                                             MarkSheet.attempt == attempt))


def failed_in(db: Session, period_id: uuid.UUID, module_id: uuid.UUID, sheet: MarkSheet | None) -> list[Student]:
    """Registered students who did not pass a published sheet: the class of the resit that follows it."""
    if sheet is None or sheet.status != "published":
        return []
    failed = set(db.scalars(select(Mark.student_id).where(Mark.sheet_id == sheet.id, Mark.passed.is_not(True))))
    return [s for s in registered(db, period_id, module_id) if s.id in failed]


def class_list(db: Session, period_id: uuid.UUID, module_id: uuid.UUID, kind: str = "normal") -> list[Student]:
    """The students of a sheet: those registered for the module; for the (latest) resit, those who failed the
    sitting before it."""
    if kind == "normal":
        return registered(db, period_id, module_id)
    latest = sheet_status(db, period_id, module_id, "resit")
    before = sheet_at(db, period_id, module_id, (latest.attempt if latest else 1) - 1)
    return failed_in(db, period_id, module_id, before)


def next_resit(db: Session, business: Business, period_id: uuid.UUID, module_id: uuid.UUID) -> dict | None:
    """The resit the registrar's office could open now: after the latest published sitting, if some students failed
    it and the university allows another resit."""
    latest = sheet_status(db, period_id, module_id, "resit") or sheet_status(db, period_id, module_id)
    if latest is None or latest.status != "published" or latest.attempt + 1 > business.max_resits:
        return None
    students = failed_in(db, period_id, module_id, latest)
    return {"attempt": latest.attempt + 1, "students": students, "after": latest} if students else None


def sheet_status(db: Session, period_id: uuid.UUID, module_id: uuid.UUID, kind: str = "normal") -> MarkSheet | None:
    """A module's first sheet, or its latest resit."""
    return db.scalar(select(MarkSheet).where(MarkSheet.period_id == period_id, MarkSheet.module_id == module_id,
                                             MarkSheet.kind == kind).order_by(MarkSheet.attempt.desc()).limit(1))


def sheet_meta(s: MarkSheet | None) -> dict:
    if s is None:
        return {"id": None, "status": "draft", "kind": "normal", "attempt": 0, "note": None}
    return {"id": str(s.id), "status": s.status, "kind": s.kind, "attempt": s.attempt, "note": s.note, "submitted_by": s.submitted_by,
            "submitted_at": s.submitted_at.isoformat() if s.submitted_at else None, "checked_by": s.checked_by,
            "approved_by": s.approved_by, "published_by": s.published_by,
            "published_at": s.published_at.isoformat() if s.published_at else None}


def or_done():
    return or_(Mark.total.is_not(None), Mark.absent.is_(True))


def approvers(module: Module) -> dict:
    d, sc = module.department, module.department.school
    return {"head": {"name": d.head_name, "email": d.head_email} if d.head_email else None,
            "dean": {"name": sc.dean_name, "email": sc.dean_email} if sc.dean_email else None}


# ---------- who teaches what ----------

@router.get("/mine")
def my_modules(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The modules the signed-in lecturer teaches, latest periods first, with their sheets (and resits)."""
    out = []
    for t in db.scalars(select(Teaching).join(Period, Period.id == Teaching.period_id)
                        .where(Teaching.lecturer_email == _email(person)).order_by(Period.starts_on.desc())):
        for kind in ("normal", "resit"):
            s = sheet_status(db, t.period_id, t.module_id, kind)
            if kind == "resit" and s is None:
                continue
            out.append({"period_id": str(t.period_id), "period": t.period.name, "year": t.period.year.name,
                        "module_id": str(t.module_id), "code": t.module.code, "title": t.module.title, "kind": kind,
                        "students": len(class_list(db, t.period_id, t.module_id, kind)), "status": sheet_meta(s)["status"]})
    return out


@router.get("/approvals")
def my_approvals(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """What waits for the signed-in head of department or dean: mark sheets at their step, and (heads) students'
    own registrations to approve."""
    email = _email(person)
    heads = {d.id for d in db.scalars(select(Department).where(Department.head_email == email))}
    deans = {sc.id for sc in db.scalars(select(School).where(School.dean_email == email))}
    sheets = []
    if heads or deans:
        for s, module in db.execute(select(MarkSheet, Module).join(Module, Module.id == MarkSheet.module_id)
                                    .where(MarkSheet.status.in_(("submitted", "checked"))).order_by(MarkSheet.updated_at)).all():
            d = module.department
            mine = (s.status == "submitted" and (d.id in heads or (not d.head_email and d.school_id in deans))) or (
                s.status == "checked" and d.school_id in deans)
            if mine:
                sheets.append({"period_id": str(s.period_id), "period": s.period.name, "module_id": str(module.id),
                               "code": module.code, "title": module.title, "kind": s.kind, "status": s.status,
                               "submitted_by": s.submitted_by, "students": db.scalar(
                                   select(func.count()).select_from(Mark).where(Mark.sheet_id == s.id))})
    requests = []
    if heads:
        for r in db.scalars(select(Registration).join(Programme, Programme.id == Registration.programme_id)
                            .where(Registration.status == "requested", Programme.department_id.in_(heads))
                            .order_by(Registration.created_at)):
            requests.append({"period_id": str(r.period_id), "period": r.period.name, "student_id": str(r.student_id),
                             "student": r.student.full_name, "reg_number": r.student.reg_number,
                             "programme": r.student.programme.code, "modules": len(r.modules)})
    return {"is_head": bool(heads), "is_dean": bool(deans), "sheets": sheets, "registrations": requests}


@router.get("/{period_id}/sheets")
def period_sheets(period_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Every module taught in the period (registered students or a lecturer), with lecturers, approvers and sheets."""
    period = _get(db, person, Period, period_id)
    business = db.get(Business, person.org_id)
    module_ids: set[uuid.UUID] = set()
    for modules in db.scalars(select(Registration.modules).where(Registration.period_id == period.id,
                                                                 Registration.status == "registered")):
        module_ids |= {uuid.UUID(m) for m in modules}
    teaching = list(db.scalars(select(Teaching).where(Teaching.period_id == period.id)))
    module_ids |= {t.module_id for t in teaching}
    out = []
    for m in db.scalars(select(Module).where(Module.id.in_(module_ids)).order_by(Module.code)) if module_ids else []:
        s = sheet_status(db, period.id, m.id)
        resit = sheet_status(db, period.id, m.id, "resit")
        entered = db.scalar(select(func.count()).select_from(Mark).where(Mark.sheet_id == s.id, or_done())) if s else 0
        upcoming = next_resit(db, business, period.id, m.id)
        failed = len(upcoming["students"]) if upcoming else 0
        out.append({"module_id": str(m.id), "code": m.code, "title": m.title, "credits": m.credits,
                    "lecturers": [{"id": str(t.id), "email": t.lecturer_email, "name": t.lecturer_name}
                                  for t in teaching if t.module_id == m.id],
                    "students": len(class_list(db, period.id, m.id)), "entered": entered, "sheet": sheet_meta(s),
                    "approvers": approvers(m), "failed": failed, "resit": sheet_meta(resit) if resit else None,
                    "next_resit": upcoming["attempt"] if upcoming else None})
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name}, "modules": out}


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

def can_edit(db: Session, person: Person, s: MarkSheet | None, period_id: uuid.UUID, module: Module) -> bool:
    status = s.status if s else "draft"
    if status == "draft":
        return person.can_manage or teaches(db, person, period_id, module.id)
    return person.can_manage and status in ("submitted", "checked")


def next_step(person: Person, s: MarkSheet, module: Module) -> str | None:
    """What the person may do now: "check" (head), "approve" (dean), "publish" (registrar's office), or nothing."""
    d, sc = module.department, module.department.school
    if s.status == "submitted":
        if person.can_manage or is_head(person, module) or (not d.head_email and is_dean(person, module)):
            return "approve"
    elif s.status == "checked":
        if person.can_manage or is_dean(person, module):
            return "approve"
    elif s.status == "approved" and person.can_manage:
        return "publish"
    _ = sc
    return None


def sheet_out(db: Session, person: Person, period: Period, module: Module, kind: str = "normal") -> dict:
    s = sheet_status(db, period.id, module.id, kind)
    marks = {m.student_id: m for m in db.scalars(select(Mark).where(Mark.sheet_id == s.id))} if s else {}
    minimum = db.get(Business, person.org_id).min_attendance
    present = attendance.rates(db, period.id, module.id)
    rows = []
    for st in class_list(db, period.id, module.id, kind):
        m = marks.get(st.id)
        rows.append({"student_id": str(st.id), "reg_number": st.reg_number, "name": st.full_name,
                     "attendance": attendance.summary(present.get(st.id), minimum),
                     "parts": m.parts if m else {}, "absent": m.absent if m else False,
                     "mark": f"{m.total}" if m and m.total is not None else None, "grade": m.grade if m else None,
                     "passed": m.passed if m else None})
    step = next_step(person, s, module) if s else None
    can_return = s is not None and (step is not None or (person.can_manage and s.status == "published"))
    return {"period": {"id": str(period.id), "name": period.name, "year": period.year.name},
            "module": {"id": str(module.id), "code": module.code, "title": module.title, "credits": module.credits},
            "kind": kind, "parts": s.parts if s else (RESIT_PARTS if kind == "resit" else module.assessment),
            "sheet": sheet_meta(s), "editable": can_edit(db, person, s, period.id, module), "can_manage": person.can_manage,
            "next": step, "can_return": can_return, "approvers": approvers(module), "min_attendance": minimum,
            "students": rows}


@router.get("/{period_id}/modules/{module_id}")
def get_sheet(period_id: uuid.UUID, module_id: uuid.UUID, kind: Kind = "normal", person: Person = Depends(current_person),
              db: Session = Depends(tenant_db)):
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module)
    if kind == "resit" and sheet_status(db, period.id, module.id, "resit") is None:
        raise problem(404, "not_found")
    return sheet_out(db, person, period, module, kind)


class MarkIn(BaseModel):
    student_id: uuid.UUID
    parts: dict[str, float | None] = Field(default_factory=dict)
    absent: bool = False


class SheetIn(BaseModel):
    marks: list[MarkIn] = Field(max_length=2000)


def _sheet(db: Session, person: Person, period: Period, module: Module, kind: str = "normal") -> MarkSheet:
    s = sheet_status(db, period.id, module.id, kind)
    if s is None:
        if kind == "resit":
            raise problem(404, "not_found")
        s = MarkSheet(org_id=person.org_id, period_id=period.id, module_id=module.id, parts=module.assessment,
                      status="draft", kind="normal")
        db.add(s)
        db.flush()
    return s


@router.post("/{period_id}/modules/{module_id}/resit", status_code=201)
def open_resit(period_id: uuid.UUID, module_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """A resit sheet for the students who failed the module's latest published sitting (one part, out of 100);
    the university's resit fee, if any, is charged to each of them."""
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    business = db.get(Business, person.org_id)
    latest = sheet_status(db, period.id, module.id, "resit") or sheet_status(db, period.id, module.id)
    if latest is None or latest.status != "published":
        raise problem(409, "not_published" if latest is None or latest.kind == "normal" else "already_exists")
    if latest.attempt + 1 > business.max_resits:
        raise problem(409, "no_more_resits")
    upcoming = next_resit(db, business, period.id, module.id)
    if upcoming is None:
        raise problem(409, "nobody_failed")
    sheet = MarkSheet(org_id=person.org_id, period_id=period.id, module_id=module.id, parts=RESIT_PARTS, status="draft",
                      kind="resit", attempt=upcoming["attempt"])
    db.add(sheet)
    db.flush()
    if business.resit_fee:
        reason = f"Resit fee: {module.code}" + (f" (resit {sheet.attempt})" if sheet.attempt > 1 else "")
        for st in upcoming["students"]:
            db.add(Adjustment(org_id=person.org_id, student_id=st.id, year_id=period.year_id, kind="charge",
                              amount=business.resit_fee, reason=reason[:300], resit_sheet_id=sheet.id, user_name=who(person)))
    db.commit()
    return sheet_out(db, person, period, module, "resit")


@router.put("/{period_id}/modules/{module_id}")
def save_marks(period_id: uuid.UUID, module_id: uuid.UUID, data: SheetIn, kind: Kind = "normal",
               person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module)
    s = _sheet(db, person, period, module, kind)
    if not can_edit(db, person, s, period.id, module):
        raise problem(409, "sheet_locked")
    allowed = {st.id: st for st in class_list(db, period.id, module.id, kind)}
    names = {p["name"] for p in s.parts}
    marks = {m.student_id: m for m in db.scalars(select(Mark).where(Mark.sheet_id == s.id))}
    cap = kind == "resit" and db.get(Business, person.org_id).resit_cap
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
        results.work_out(m, s.parts, scales[st.programme_id], resit_cap=cap)
    s.updated_at = utcnow()
    db.commit()
    return sheet_out(db, person, period, module, kind)


@router.post("/{period_id}/modules/{module_id}/submit")
def submit(period_id: uuid.UUID, module_id: uuid.UUID, kind: Kind = "normal", person: Person = Depends(current_person),
           db: Session = Depends(tenant_db)):
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module)
    s = _sheet(db, person, period, module, kind)
    if s.status != "draft" or not (person.can_manage or teaches(db, person, period.id, module.id)):
        raise problem(409, "sheet_wrong_state")
    students = class_list(db, period.id, module.id, kind)
    done = {m.student_id for m in db.scalars(select(Mark).where(Mark.sheet_id == s.id, or_done()))}
    if not students or any(st.id not in done for st in students):
        raise problem(409, "marks_missing")
    s.status, s.submitted_by, s.submitted_at, s.note = "submitted", who(person), utcnow(), None
    db.commit()
    return sheet_out(db, person, period, module, kind)


@router.post("/{period_id}/modules/{module_id}/approve")
def approve(period_id: uuid.UUID, module_id: uuid.UUID, kind: Kind = "normal", person: Person = Depends(current_person),
            db: Session = Depends(tenant_db)):
    """The next approval: the head of department checks (submitted -> checked, or approved when the school has no
    dean), the dean approves (checked -> approved)."""
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module)
    s = _sheet(db, person, period, module, kind)
    if next_step(person, s, module) != "approve":
        raise problem(409, "sheet_wrong_state") if person.can_manage else problem(403, "not_your_step")
    now, name = utcnow(), who(person)
    has_dean = bool(module.department.school.dean_email)
    if s.status == "submitted" and has_dean and not (is_dean(person, module) and not module.department.head_email):
        s.status, s.checked_by, s.checked_at = "checked", name, now
    else:
        if s.status == "submitted":
            s.checked_by, s.checked_at = name, now
        s.status, s.approved_by, s.approved_at = "approved", name, now
    db.commit()
    return sheet_out(db, person, period, module, kind)


@router.post("/{period_id}/modules/{module_id}/publish")
def publish(period_id: uuid.UUID, module_id: uuid.UUID, kind: Kind = "normal", person: Person = Depends(manager),
            db: Session = Depends(tenant_db)):
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    s = _sheet(db, person, period, module, kind)
    if s.status != "approved":
        raise problem(409, "sheet_wrong_state")
    s.status, s.published_by, s.published_at = "published", who(person), utcnow()
    db.commit()
    return sheet_out(db, person, period, module, kind)


class NoteIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/{period_id}/modules/{module_id}/return")
def send_back(period_id: uuid.UUID, module_id: uuid.UUID, data: NoteIn, kind: Kind = "normal",
              person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Back to the lecturer with a note: by whoever's step it is (or the registrar's office); a published sheet is
    reopened by the registrar's office only."""
    period, module = _get(db, person, Period, period_id), _get(db, person, Module, module_id)
    _allowed(db, person, period.id, module)
    s = _sheet(db, person, period, module, kind)
    if s.status == "draft":
        raise problem(409, "sheet_wrong_state")
    if not (person.can_manage or next_step(person, s, module) == "approve"):
        raise problem(403, "not_your_step")
    if s.status == "published" and sheet_at(db, period.id, module.id, s.attempt + 1) is not None:
        raise problem(409, "resit_exists")  # the next resit's class list comes from this sheet
    s.status, s.note = "draft", clean(data.note)
    s.checked_by = s.checked_at = s.approved_by = s.approved_at = s.published_by = s.published_at = None
    db.commit()
    return sheet_out(db, person, period, module, kind)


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
