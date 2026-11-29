"""Training: what a course is about, who must take it and by when, when and where it happens, the files
and links to study, a quiz with a pass mark, and everyone's results.

Who takes a course (its audience): nobody automatically, everyone working here, people who join (they get
it on joining, due a set number of days later), or chosen departments and people. HR may add anyone by hand.
A course is done when the quiz is passed (if it has one) and attendance is recorded (if it has sessions);
HR can also mark it done. A course that must be renewed (first aid every 24 months...) comes back when it
expires; the history of completions stays in the person's training record.
"""

import csv
import io
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify
from .. import richtext
from ..auth import Person, current_person, manager
from ..models import (
    Business,
    Course,
    CourseMaterial,
    CourseSession,
    Department,
    Employee,
    Enrollment,
    QuizAttempt,
    QuizQuestion,
    Training,
)
from .api import clean, my_employee, problem, tenant_db, today, who
from .growth import add_months

router = APIRouter(prefix="/api")

MAX_MATERIAL = 25_000_000
LETTERS = "ABCDEFGHIJ"


# ---------- courses ----------

class CourseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=6_000_000)  # formatted text (pictures inside), cleaned
    category: str | None = Field(default=None, max_length=60)
    valid_months: int | None = Field(default=None, ge=1, le=240)
    is_active: bool = True
    mandatory: bool = False
    audience: Literal["none", "everyone", "new_joiners", "selected"] = "none"
    department_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    employee_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2000)
    due_date: date | None = None
    due_days: int | None = Field(default=None, ge=1, le=365)
    pass_mark: int = Field(default=70, ge=0, le=100)
    max_attempts: int = Field(default=3, ge=0, le=50)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def status_of(e: Enrollment, course: Course, now: date) -> str:
    if e.completed_on is not None:
        return "completed"
    if e.due_date is not None and e.due_date < now:
        return "overdue"
    return "in_progress" if e.attempts or e.attended else "assigned"


def course_out(c: Course, enrollments: list[Enrollment] | None = None) -> dict:
    data = {"id": str(c.id), "name": c.name, "description": richtext.show(c.description), "category": c.category,
            "valid_months": c.valid_months, "is_active": c.is_active, "mandatory": c.mandatory, "audience": c.audience,
            "department_ids": c.department_ids or [], "employee_ids": c.employee_ids or [],
            "due_date": c.due_date.isoformat() if c.due_date else None, "due_days": c.due_days,
            "pass_mark": c.pass_mark, "max_attempts": c.max_attempts, "questions": len(c.questions),
            "materials": len(c.materials), "next_session": None}
    now = utcnow_naive()
    upcoming = [s for s in c.sessions if s.ends_at.replace(tzinfo=None) >= now]
    if upcoming:
        data["next_session"] = session_out(upcoming[0])
    if enrollments is not None:
        n = today()
        states = [status_of(e, c, n) for e in enrollments]
        data["people"] = len(states)
        data["completed"] = states.count("completed")
        data["overdue"] = states.count("overdue")
    return data


def utcnow_naive() -> datetime:
    from ..models import utcnow
    return utcnow().replace(tzinfo=None)


def get_course(db: Session, person: Person, course_id: uuid.UUID) -> Course:
    c = db.scalar(select(Course).where(Course.id == course_id, Course.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found")
    return c


def complete(db: Session, e: Enrollment, on: date, user: str) -> None:
    """Done: kept in the person's training record too (with its expiry)."""
    if e.completed_on is not None:
        return
    e.completed_on = on
    c = e.course
    t = Training(org_id=e.org_id, employee_id=e.employee_id, course_id=c.id, completed_on=on,
                 expires_on=add_months(on, c.valid_months) if c.valid_months else None, note=None, user_name=user)
    db.add(t)
    db.flush()
    emp = e.employee or db.get(Employee, e.employee_id)
    slug = db.get(Business, e.org_id).slug
    notify.queue(db, e.org_id, emp.email, f"Well done: {c.name} completed",
                 f"Hello {emp.first_name},\n\nYou completed \"{c.name}\". Your certificate is ready in My training: "
                 f"{notify.link(slug, '/my-training')}", "training_done", f"train-done:{t.id}")


def maybe_complete(db: Session, e: Enrollment, user: str) -> None:
    c = e.course
    quiz_ok = not c.questions or (e.best_score is not None and e.best_score >= c.pass_mark)
    attended_ok = not c.sessions or e.attended
    if quiz_ok and attended_ok and (c.questions or c.sessions):
        complete(db, e, today(), user)


def tell_assigned(db: Session, e: Enrollment, c: Course) -> None:
    """Email the person that a training was given to them."""
    if not c.is_active:
        return
    emp = e.employee or db.get(Employee, e.employee_id)
    business = db.get(Business, c.org_id)
    due = f" It is due on {e.due_date:%d %b %Y}." if e.due_date else ""
    kind = "a mandatory training" if c.mandatory else "a training"
    notify.queue(db, c.org_id, emp.email, f"New training: {c.name}",
                 f"Hello {emp.first_name},\n\nYou have {kind}: \"{c.name}\".{due}\n"
                 + (f"\n{richtext.plain(c.description)}\n" if c.description else "")
                 + f"\nOpen it here: {notify.link(business.slug, '/my-training')}", "training_assigned", f"train-new:{e.id}")


def sync(db: Session, c: Course) -> list[Enrollment]:
    """Bring a course's people in line with its audience; renewals come back when they expire."""
    now = today()
    have = {e.employee_id: e for e in db.scalars(select(Enrollment).where(Enrollment.course_id == c.id))}
    wanted: dict[uuid.UUID, date | None] = {}
    if c.is_active and c.audience != "none":
        people = db.scalars(select(Employee).where(Employee.org_id == c.org_id, Employee.status == "active")).all()
        departments = {str(d) for d in c.department_ids or []}
        chosen = {str(i) for i in c.employee_ids or []}
        since = (c.created_on or now) - timedelta(days=c.due_days or 30)
        for p in people:
            if c.audience == "everyone":
                wanted[p.id] = c.due_date
            elif c.audience == "new_joiners" and p.hire_date >= since:
                wanted[p.id] = p.hire_date + timedelta(days=c.due_days) if c.due_days else c.due_date
            elif c.audience == "selected" and (str(p.id) in chosen or (p.department_id and str(p.department_id) in departments)):
                wanted[p.id] = c.due_date
    for employee_id, due in wanted.items():
        e = have.get(employee_id)
        if e is None:
            e = Enrollment(org_id=c.org_id, course_id=c.id, course=c, employee_id=employee_id, source="rule", due_date=due,
                           attended=False, attempts=0)
            db.add(e)
            db.flush()
            tell_assigned(db, e, c)
            have[employee_id] = e
        elif e.source == "rule" and e.completed_on is None:
            e.due_date = due
    for employee_id, e in list(have.items()):
        if e.source == "rule" and employee_id not in wanted and e.completed_on is None and not e.attempts and not e.attended:
            db.delete(e)
            del have[employee_id]
            continue
        if e.completed_on is not None and c.valid_months:
            expires = add_months(e.completed_on, c.valid_months)
            if expires < now:  # to take again
                e.completed_on, e.attended, e.best_score, e.attempts, e.due_date = None, False, None, 0, expires
    db.flush()
    return list(have.values())


def _apply(db: Session, person: Person, c: Course, data: CourseIn) -> None:
    clash = db.scalar(select(Course.id).where(Course.org_id == person.org_id, Course.name == data.name))
    if clash and clash != c.id:
        raise problem(409, "name_taken", "name")
    if data.audience == "new_joiners" and not data.due_days:
        raise problem(422, "required", "due_days")
    if data.audience == "selected" and not data.department_ids and not data.employee_ids:
        raise problem(422, "required", "department_ids")
    known = set(db.scalars(select(Department.id).where(Department.org_id == person.org_id)))
    if any(d not in known for d in data.department_ids):
        raise problem(404, "not_found", "department_ids")
    staff = set(db.scalars(select(Employee.id).where(Employee.org_id == person.org_id)))
    if any(i not in staff for i in data.employee_ids):
        raise problem(404, "not_found", "employee_ids")
    description = richtext.clean(data.description)
    if len(richtext.plain(description)) > 2000:
        raise problem(422, "too_long", "description")
    c.name, c.description, c.category = data.name, (None if richtext.is_empty(description) else description), clean(data.category)
    c.valid_months, c.is_active, c.mandatory, c.audience = data.valid_months, data.is_active, data.mandatory, data.audience
    c.department_ids = [str(d) for d in data.department_ids] if data.audience == "selected" else []
    c.employee_ids = [str(i) for i in data.employee_ids] if data.audience == "selected" else []
    c.due_date, c.due_days = data.due_date, data.due_days if data.audience == "new_joiners" else None
    c.pass_mark, c.max_attempts = data.pass_mark, data.max_attempts
    if c.created_on is None:
        c.created_on = today()


@router.get("/courses")
def list_courses(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Course).where(Course.org_id == person.org_id).order_by(Course.name)).all()
    if not person.can_manage:
        return [course_out(c) for c in rows if c.is_active]
    out = [course_out(c, sync(db, c)) for c in rows]
    db.commit()
    return out


@router.post("/courses", status_code=201)
def create_course(data: CourseIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = Course(org_id=person.org_id)
    _apply(db, person, c, data)
    db.add(c)
    db.flush()
    out = course_out(c, sync(db, c))
    db.commit()
    return out


@router.put("/courses/{course_id}")
def update_course(course_id: uuid.UUID, data: CourseIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = get_course(db, person, course_id)
    _apply(db, person, c, data)
    out = course_out(c, sync(db, c))
    db.commit()
    return out


@router.get("/courses/{course_id}")
def course_detail(course_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Everything about a course for HR: sessions, files, the quiz with its answers, and everyone's results."""
    c = get_course(db, person, course_id)
    enrollments = sync(db, c)
    db.commit()
    now = today()
    data = course_out(c, enrollments)
    data["sessions"] = [session_out(s) for s in c.sessions]
    data["materials_list"] = [material_out(m) for m in c.materials]
    data["quiz"] = [question_out(q, answers=True) for q in c.questions]
    rows = sorted(enrollments, key=lambda e: e.employee.full_name)
    data["enrollments"] = [enrollment_out(e, now) for e in rows]
    # How many got each question right, on their latest attempt.
    latest: dict[uuid.UUID, QuizAttempt] = {}
    ids = [e.id for e in rows]
    if ids:
        for a in db.scalars(select(QuizAttempt).where(QuizAttempt.enrollment_id.in_(ids)).order_by(QuizAttempt.created_at)):
            latest[a.enrollment_id] = a
    stats = []
    for q in c.questions:
        answered = [a for a in latest.values() if str(q.id) in a.answers]
        right = sum(1 for a in answered if sorted(a.answers[str(q.id)]) == sorted(q.correct))
        stats.append({"id": str(q.id), "text": q.text, "answered": len(answered), "right": right})
    data["question_stats"] = stats
    scores = [e.best_score for e in rows if e.best_score is not None]
    data["average_score"] = round(sum(scores) / len(scores)) if scores else None
    return data


def certificate_of(e: Enrollment) -> str | None:
    """The latest completion's training record, for its certificate."""
    if e.completed_on is None:
        return None
    from sqlalchemy.orm import object_session
    db = object_session(e)
    found = db.scalar(select(Training.id).where(Training.employee_id == e.employee_id, Training.course_id == e.course_id)
                      .order_by(Training.completed_on.desc()).limit(1)) if db else None
    return str(found) if found else None


def enrollment_out(e: Enrollment, now: date) -> dict:
    emp = e.employee
    return {"certificate_id": certificate_of(e), "id": str(e.id), "employee_id": str(e.employee_id), "employee": emp.full_name,
            "department": emp.department.name if emp.department else None, "source": e.source,
            "due_date": e.due_date.isoformat() if e.due_date else None, "attended": e.attended,
            "completed_on": e.completed_on.isoformat() if e.completed_on else None, "best_score": e.best_score,
            "attempts": e.attempts, "status": status_of(e, e.course, now)}


# ---------- people on a course ----------

class AddPeopleIn(BaseModel):
    employee_ids: list[uuid.UUID] = Field(min_length=1, max_length=2000)
    due_date: date | None = None


@router.post("/courses/{course_id}/enrollments", status_code=201)
def add_people(course_id: uuid.UUID, data: AddPeopleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = get_course(db, person, course_id)
    have = set(db.scalars(select(Enrollment.employee_id).where(Enrollment.course_id == c.id)))
    for employee_id in data.employee_ids:
        emp = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.org_id == person.org_id))
        if emp is None:
            raise problem(404, "not_found", "employee_ids")
        if emp.id not in have:
            e = Enrollment(org_id=person.org_id, course_id=c.id, employee_id=emp.id, employee=emp, source="manual",
                           due_date=data.due_date or c.due_date, attended=False, attempts=0)
            db.add(e)
            db.flush()
            tell_assigned(db, e, c)
            have.add(emp.id)
    db.commit()
    return course_detail(c.id, person, db)


class EnrollmentIn(BaseModel):
    attended: bool | None = None
    completed: bool | None = None
    due_date: date | None = None


def get_enrollment(db: Session, person: Person, enrollment_id: uuid.UUID) -> Enrollment:
    e = db.scalar(select(Enrollment).where(Enrollment.id == enrollment_id, Enrollment.org_id == person.org_id))
    if e is None:
        raise problem(404, "not_found")
    return e


@router.put("/enrollments/{enrollment_id}")
def update_enrollment(enrollment_id: uuid.UUID, data: EnrollmentIn, person: Person = Depends(manager),
                      db: Session = Depends(tenant_db)):
    """HR records attendance, moves a due date, or marks the training done (or not done)."""
    e = get_enrollment(db, person, enrollment_id)
    if data.due_date is not None:
        e.due_date = data.due_date
    if data.attended is not None:
        e.attended = data.attended
    if data.completed is True:
        complete(db, e, today(), who(person))
    elif data.completed is False:
        e.completed_on = None
    elif data.attended:
        maybe_complete(db, e, who(person))
    db.commit()
    return enrollment_out(e, today())


@router.delete("/enrollments/{enrollment_id}", status_code=204)
def remove_enrollment(enrollment_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    e = get_enrollment(db, person, enrollment_id)
    if e.source == "rule" and e.course.audience != "none":
        raise problem(409, "enrollment_by_rule")  # change who the course is for instead
    db.delete(e)
    db.commit()
    return Response(status_code=204)


# ---------- sessions ----------

class SessionIn(BaseModel):
    starts_at: datetime
    ends_at: datetime
    location: str | None = Field(default=None, max_length=160)
    online_link: str | None = Field(default=None, max_length=500)
    trainer: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=500)


def session_out(s: CourseSession) -> dict:
    return {"id": str(s.id), "course_id": str(s.course_id), "starts_at": s.starts_at.isoformat(), "ends_at": s.ends_at.isoformat(),
            "location": s.location, "online_link": s.online_link, "trainer": s.trainer, "note": s.note}


def _web_link(url: str | None, field: str) -> str | None:
    url = clean(url)
    if url and not re.match(r"^https?://[^\s]+$", url):
        raise problem(422, "bad_link", field)
    return url


def _session_apply(s: CourseSession, data: SessionIn) -> None:
    if data.starts_at.tzinfo is None or data.ends_at.tzinfo is None:
        raise problem(422, "invalid", "starts_at")
    if data.ends_at <= data.starts_at:
        raise problem(422, "ends_before_start", "ends_at")
    s.starts_at, s.ends_at = data.starts_at, data.ends_at
    s.location, s.trainer, s.note = clean(data.location), clean(data.trainer), clean(data.note)
    s.online_link = _web_link(data.online_link, "online_link")


@router.post("/courses/{course_id}/sessions", status_code=201)
def add_session(course_id: uuid.UUID, data: SessionIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = get_course(db, person, course_id)
    s = CourseSession(org_id=person.org_id, course_id=c.id)
    _session_apply(s, data)
    c.sessions.append(s)
    db.commit()
    return session_out(s)


def get_session(db: Session, person: Person, session_id: uuid.UUID) -> CourseSession:
    s = db.scalar(select(CourseSession).where(CourseSession.id == session_id, CourseSession.org_id == person.org_id))
    if s is None:
        raise problem(404, "not_found")
    return s


@router.put("/sessions/{session_id}")
def update_session(session_id: uuid.UUID, data: SessionIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = get_session(db, person, session_id)
    _session_apply(s, data)
    db.commit()
    return session_out(s)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    db.delete(get_session(db, person, session_id))
    db.commit()
    return Response(status_code=204)


# ---------- files and links ----------

SIGNATURES = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x1a\x45\xdf\xa3", "video/webm", ".webm"),
)
OFFICE = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}
PLAYABLE = {"application/pdf", "image/png", "image/jpeg", "video/mp4", "video/webm"}


def file_type(raw: bytes, filename: str) -> tuple[str, str]:
    """The real type, from the file's first bytes (not from what the browser says)."""
    for magic, content_type, ext in SIGNATURES:
        if raw.startswith(magic):
            return content_type, ext
    if raw[4:8] == b"ftyp":  # MP4 / M4V / MOV family
        return "video/mp4", ".mp4"
    if raw.startswith(b"PK\x03\x04"):
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if ext in OFFICE:
            return OFFICE[ext], ext
    raise problem(415, "file_type")


def material_out(m: CourseMaterial) -> dict:
    return {"id": str(m.id), "kind": m.kind, "title": m.title, "url": m.url, "filename": m.filename,
            "content_type": m.content_type, "size": m.size,
            "media": "video" if (m.content_type or "").startswith("video/") else "pdf" if m.content_type == "application/pdf"
            else "image" if (m.content_type or "").startswith("image/") else "link" if m.kind == "link" else "file"}


class LinkIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    url: str = Field(min_length=1, max_length=500)


@router.post("/courses/{course_id}/materials/link", status_code=201)
def add_link(course_id: uuid.UUID, data: LinkIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = get_course(db, person, course_id)
    m = CourseMaterial(org_id=person.org_id, course_id=c.id, kind="link", title=data.title.strip(),
                       url=_web_link(data.url, "url"), size=0, position=len(c.materials), user_name=who(person))
    c.materials.append(m)
    db.commit()
    return material_out(m)


@router.post("/courses/{course_id}/materials/file", status_code=201)
async def add_file(course_id: uuid.UUID, request: Request, title: str = Query(min_length=1, max_length=160),
                   filename: str = Query(default="file", max_length=200), person: Person = Depends(manager),
                   db: Session = Depends(tenant_db)):
    """The file is the request body: PDF, video (MP4, WebM), image, Word, Excel or PowerPoint, up to 25 MB.
    Longer videos are better shared as a link (YouTube, Google Drive...)."""
    c = get_course(db, person, course_id)
    raw = await request.body()
    if not raw:
        raise problem(422, "file_empty")
    if len(raw) > MAX_MATERIAL:
        raise problem(413, "file_too_big")
    content_type, ext = file_type(raw, filename)
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    stem = re.sub(r"[^A-Za-z0-9 ._-]+", "", stem).strip(" .")[:100] or "file"
    m = CourseMaterial(org_id=person.org_id, course_id=c.id, kind="file", title=title.strip(), filename=stem + ext,
                       content_type=content_type, size=len(raw), data=raw, position=len(c.materials), user_name=who(person))
    c.materials.append(m)
    db.commit()
    return material_out(m)


def get_material(db: Session, person: Person, material_id: uuid.UUID) -> CourseMaterial:
    m = db.scalar(select(CourseMaterial).where(CourseMaterial.id == material_id, CourseMaterial.org_id == person.org_id))
    if m is None:
        raise problem(404, "not_found")
    return m


@router.get("/materials/{material_id}")
def open_material(material_id: uuid.UUID, download: bool = False, person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    """For HR, and for people on the course. PDFs, images and videos open in the browser; the rest download."""
    m = get_material(db, person, material_id)
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None or db.scalar(select(Enrollment.id).where(Enrollment.course_id == m.course_id,
                                                                  Enrollment.employee_id == mine.id)) is None:
            raise problem(404, "not_found")
    if m.kind != "file":
        raise problem(404, "not_found")
    inline = m.content_type in PLAYABLE and not download
    return Response(m.data, media_type=m.content_type, headers={
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{m.filename}"',
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'; media-src 'self'; object-src 'self'"})


@router.delete("/materials/{material_id}", status_code=204)
def delete_material(material_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    db.delete(get_material(db, person, material_id))
    db.commit()
    return Response(status_code=204)


# ---------- quiz ----------

class QuestionIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    options: list[str] = Field(min_length=2, max_length=10)
    correct: list[int] = Field(min_length=1, max_length=10)
    points: int = Field(default=1, ge=1, le=100)

    @field_validator("options")
    @classmethod
    def _options(cls, v: list[str]) -> list[str]:
        v = [o.strip()[:300] for o in v]
        if any(not o for o in v):
            raise ValueError("empty option")
        return v


def question_out(q: QuizQuestion, answers: bool) -> dict:
    data = {"id": str(q.id), "text": q.text, "kind": q.kind, "options": q.options, "points": q.points}
    if answers:
        data["correct"] = q.correct
    return data


def _questions(c: Course, person: Person, items: list[QuestionIn], start: int) -> list[QuizQuestion]:
    made = []
    for i, item in enumerate(items):
        correct = sorted(set(item.correct))
        if any(n < 0 or n >= len(item.options) for n in correct):
            raise problem(422, "bad_answer", f"questions.{i}")
        made.append(QuizQuestion(org_id=person.org_id, course_id=c.id, text=item.text.strip(), options=item.options,
                                 correct=correct, kind="multiple" if len(correct) > 1 else "single", points=item.points,
                                 position=start + i))
    return made


@router.put("/courses/{course_id}/questions")
def save_questions(course_id: uuid.UUID, items: list[QuestionIn], person: Person = Depends(manager),
                   db: Session = Depends(tenant_db)):
    """Replace the whole quiz. Results already given keep their score."""
    c = get_course(db, person, course_id)
    if len(items) > 200:
        raise problem(422, "too_many", "questions")
    c.questions.clear()
    db.flush()
    c.questions.extend(_questions(c, person, items, 0))
    db.commit()
    return [question_out(q, answers=True) for q in c.questions]


def parse_questions(text: str) -> tuple[list[QuestionIn], list[dict]]:
    """CSV, one question per row: Question, Correct (letters, e.g. B or A;C), Option A, Option B, ... and an
    optional Points column right after Correct when it is a number. A first row starting with 'Question' is a header."""
    rows, problems = [], []
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t", key=first.count)  # comma, semicolon (Excel in French) or tab (pasted)
    for n, row in enumerate(csv.reader(io.StringIO(text), delimiter=delimiter), start=1):
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        if n == 1 and cells[0].lower().startswith("question"):
            continue
        if len(cells) < 4:
            problems.append({"line": n, "code": "too_few_columns"})
            continue
        question, letters, rest = cells[0], cells[1].upper(), cells[2:]
        points = 1
        if rest and rest[0].isdigit():
            points, rest = int(rest[0]), rest[1:]
        options = [o for o in rest if o]
        picks = [LETTERS.find(x) for x in re.split(r"[;,\s/]+", letters) if x]
        if not question or len(options) < 2 or not picks or any(p < 0 or p >= len(options) for p in picks):
            problems.append({"line": n, "code": "bad_row"})
            continue
        try:
            rows.append(QuestionIn(text=question[:500], options=options[:10], correct=picks, points=max(1, min(points, 100))))
        except ValueError:
            problems.append({"line": n, "code": "bad_row"})
    return rows, problems


@router.post("/courses/{course_id}/questions/import")
async def import_questions(course_id: uuid.UUID, request: Request, replace: bool = False, person: Person = Depends(manager),
                           db: Session = Depends(tenant_db)):
    """Add questions from a CSV file (the request body); nothing is saved if a row is wrong."""
    c = get_course(db, person, course_id)
    raw = await request.body()
    if not raw or len(raw) > 1_000_000:
        raise problem(422, "file_empty" if not raw else "file_too_big")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    items, problems = parse_questions(text)
    if problems or not items:
        raise problem(422, "bad_rows", ",".join(str(p["line"]) for p in problems) or None)
    if replace:
        c.questions.clear()
        db.flush()
    c.questions.extend(_questions(c, person, items, len(c.questions)))
    db.commit()
    return [question_out(q, answers=True) for q in c.questions]


# ---------- my training ----------

def my_row(e: Enrollment, now: date) -> dict:
    c = e.course
    can_try = bool(c.questions) and e.completed_on is None and (c.max_attempts == 0 or e.attempts < c.max_attempts)
    return {**enrollment_out(e, now), "course": course_out(c), "sessions": [session_out(s) for s in c.sessions],
            "materials_list": [material_out(m) for m in c.materials], "can_take_quiz": can_try,
            "can_mark_done": not c.questions and not c.sessions and e.completed_on is None,
            "passed": e.best_score is not None and e.best_score >= c.pass_mark}


@router.get("/me/training")
def my_training(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """My trainings: what to take and by when, when they happen, what to study, and my results."""
    mine = my_employee(db, person)
    if mine is None:
        return []
    for c in db.scalars(select(Course).where(Course.org_id == person.org_id, Course.is_active.is_(True), Course.audience != "none")):
        sync(db, c)
    db.commit()
    now = today()
    rows = db.scalars(select(Enrollment).join(Course).where(Enrollment.employee_id == mine.id, Course.is_active.is_(True))).all()
    order = {"overdue": 0, "assigned": 1, "in_progress": 1, "completed": 2}
    return sorted((my_row(e, now) for e in rows), key=lambda r: (order[r["status"]], r["due_date"] or "9999", r["course"]["name"]))


def my_enrollment(db: Session, person: Person, enrollment_id: uuid.UUID) -> Enrollment:
    mine = my_employee(db, person)
    e = db.scalar(select(Enrollment).where(Enrollment.id == enrollment_id, Enrollment.org_id == person.org_id))
    if e is None or mine is None or e.employee_id != mine.id:
        raise problem(404, "not_found")
    return e


@router.get("/me/training/{enrollment_id}/quiz")
def my_quiz(enrollment_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = my_enrollment(db, person, enrollment_id)
    c = e.course
    if not c.questions:
        raise problem(404, "not_found")
    return {"course": c.name, "pass_mark": c.pass_mark, "attempts": e.attempts, "max_attempts": c.max_attempts,
            "questions": [question_out(q, answers=False) for q in c.questions]}


class AnswersIn(BaseModel):
    answers: dict[str, list[int]] = Field(default_factory=dict)


@router.post("/me/training/{enrollment_id}/quiz")
def answer_quiz(enrollment_id: uuid.UUID, data: AnswersIn, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    """Marked at once: the score, whether it passes, and which questions were wrong (not the right answers)."""
    e = my_enrollment(db, person, enrollment_id)
    c = e.course
    if not c.questions:
        raise problem(404, "not_found")
    if e.completed_on is not None:
        raise problem(409, "already_completed")
    if c.max_attempts and e.attempts >= c.max_attempts:
        raise problem(409, "no_attempts_left")
    total = earned = 0
    wrong, kept = [], {}
    for q in c.questions:
        chosen = sorted({n for n in data.answers.get(str(q.id), []) if 0 <= n < len(q.options)})
        kept[str(q.id)] = chosen
        total += q.points
        if chosen == sorted(q.correct):
            earned += q.points
        else:
            wrong.append(str(q.id))
    score = round(100 * earned / total) if total else 0
    passed = score >= c.pass_mark
    db.add(QuizAttempt(org_id=e.org_id, enrollment_id=e.id, answers=kept, score=score, passed=passed))
    e.attempts += 1
    e.best_score = max(e.best_score or 0, score)
    if passed:
        maybe_complete(db, e, who(person))
    db.commit()
    return {"score": score, "passed": passed, "pass_mark": c.pass_mark, "wrong": wrong, "attempts": e.attempts,
            "max_attempts": c.max_attempts, "completed": e.completed_on is not None,
            "waiting_for_attendance": passed and e.completed_on is None}


@router.post("/me/training/{enrollment_id}/done")
def mark_done(enrollment_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """For a self-study course (no quiz, no sessions): I have read or watched it."""
    e = my_enrollment(db, person, enrollment_id)
    c = e.course
    if c.questions or c.sessions:
        raise problem(409, "not_self_study")
    complete(db, e, today(), who(person))
    db.commit()
    return my_row(e, today())
