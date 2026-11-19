"""Goals, performance reviews and training.

Who sees what:
- owners, administrators and HR managers: everyone;
- a line manager (someone others report to): the people who report to them;
- staff: themselves.

Reviews: HR starts a cycle with its questions; each employee answers for themselves, then their
manager (or HR) answers and rates. The employee sees the manager's part once it is submitted.
"""

import uuid
from datetime import date

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person, manager
from ..models import Course, Employee, Goal, Review, ReviewCycle, Training, utcnow
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import get_employee

router = APIRouter(prefix="/api")


def reports_of(db: Session, mine: Employee | None) -> set[uuid.UUID]:
    """Everyone below this person in the reporting lines."""
    if mine is None:
        return set()
    found, todo = set(), [mine.id]
    while todo:
        below = db.scalars(select(Employee.id).where(Employee.manager_id.in_(todo), Employee.status == "active")).all()
        todo = [i for i in below if i not in found and i != mine.id]
        found.update(todo)
    return found


def access(db: Session, person: Person, employee_id: uuid.UUID) -> tuple[Employee, str]:
    """The employee and how the person relates to them: 'hr', 'manager' or 'self'."""
    mine = my_employee(db, person)
    if mine is not None and mine.id == employee_id:
        return mine, "self"  # even HR managers answer their own review as themselves
    if person.can_manage:
        return get_employee(db, person, employee_id), "hr"
    if employee_id in reports_of(db, mine):
        return get_employee(db, person, employee_id), "manager"
    raise problem(404, "not_found", "employee_id")


@router.get("/me/team")
def my_team(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """The people who report to the signed-in person (for line managers)."""
    ids = reports_of(db, my_employee(db, person))
    rows = db.scalars(select(Employee).where(Employee.id.in_(ids)).order_by(Employee.first_name)).all() if ids else []
    return [{"id": str(e.id), "name": e.full_name, "job_title": e.job_title} for e in rows]


# ---------- goals ----------

class GoalIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    due_date: date | None = None
    progress: int = Field(default=0, ge=0, le=100)
    status: str = Field(default="open", pattern="^(open|done|dropped)$")

    @field_validator("title")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def goal_out(g: Goal) -> dict:
    return {"id": str(g.id), "employee_id": str(g.employee_id), "employee": g.employee.full_name, "title": g.title,
            "description": g.description, "due_date": g.due_date.isoformat() if g.due_date else None,
            "progress": g.progress, "status": g.status, "user_name": g.user_name,
            "overdue": g.status == "open" and g.due_date is not None and g.due_date < today()}


@router.get("/employees/{employee_id}/goals")
def list_goals(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee, _ = access(db, person, employee_id)
    rows = db.scalars(select(Goal).where(Goal.employee_id == employee.id).order_by(Goal.status, Goal.due_date))
    return [goal_out(g) for g in rows]


@router.post("/employees/{employee_id}/goals", status_code=201)
def add_goal(employee_id: uuid.UUID, data: GoalIn, person: Person = Depends(current_person),
             db: Session = Depends(tenant_db)):
    employee, _ = access(db, person, employee_id)  # people may set their own goals too
    g = Goal(org_id=person.org_id, employee_id=employee.id, title=data.title, description=clean(data.description),
             due_date=data.due_date, progress=data.progress, status=data.status, user_name=who(person))
    db.add(g)
    db.commit()
    db.refresh(g)
    return goal_out(g)


@router.put("/goals/{goal_id}")
def update_goal(goal_id: uuid.UUID, data: GoalIn, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    g = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.org_id == person.org_id))
    if g is None:
        raise problem(404, "not_found")
    access(db, person, g.employee_id)
    g.title, g.description, g.due_date = data.title, clean(data.description), data.due_date
    g.progress, g.status = data.progress, data.status
    db.commit()
    return goal_out(g)


# ---------- reviews ----------

class CycleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    questions: list[str] = Field(min_length=1, max_length=20)
    due_date: date | None = None

    @field_validator("questions")
    @classmethod
    def _questions(cls, v: list[str]) -> list[str]:
        v = [q.strip()[:300] for q in v if q.strip()]
        if not v:
            raise ValueError("required")
        return v


def cycle_out(c: ReviewCycle, reviews: list[Review] | None = None) -> dict:
    data = {"id": str(c.id), "name": c.name, "questions": c.questions,
            "due_date": c.due_date.isoformat() if c.due_date else None, "status": c.status,
            "created_at": c.created_at.isoformat()}
    if reviews is not None:
        data["reviews"] = [{"id": str(r.id), "employee_id": str(r.employee_id), "employee": r.employee.full_name,
                            "self_done": r.self_done_at is not None, "manager_done": r.manager_done_at is not None,
                            "manager_rating": r.manager_rating} for r in reviews]
    return data


@router.get("/reviews/cycles")
def list_cycles(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(ReviewCycle).where(ReviewCycle.org_id == person.org_id).order_by(ReviewCycle.created_at.desc()))
    return [cycle_out(c) for c in rows]


@router.post("/reviews/cycles", status_code=201)
def start_cycle(data: CycleIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """A review for everyone working here now."""
    c = ReviewCycle(org_id=person.org_id, name=data.name.strip(), questions=data.questions, due_date=data.due_date,
                    status="open", user_name=who(person))
    db.add(c)
    db.flush()
    for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.status == "active")):
        db.add(Review(org_id=person.org_id, cycle_id=c.id, employee_id=e.id))
    db.commit()
    return get_cycle(c.id, person, db)


@router.get("/reviews/cycles/{cycle_id}")
def get_cycle(cycle_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = db.scalar(select(ReviewCycle).where(ReviewCycle.id == cycle_id, ReviewCycle.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found")
    reviews = db.scalars(select(Review).join(Employee).where(Review.cycle_id == c.id)
                         .order_by(Employee.first_name, Employee.last_name)).all()
    return cycle_out(c, list(reviews))


@router.post("/reviews/cycles/{cycle_id}/close")
def close_cycle(cycle_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = db.scalar(select(ReviewCycle).where(ReviewCycle.id == cycle_id, ReviewCycle.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found")
    c.status = "closed"
    db.commit()
    return cycle_out(c)


def review_out(r: Review, relation: str) -> dict:
    show_manager = relation != "self" or r.manager_done_at is not None
    return {"id": str(r.id), "cycle": r.cycle.name, "cycle_id": str(r.cycle_id), "status": r.cycle.status,
            "due_date": r.cycle.due_date.isoformat() if r.cycle.due_date else None, "questions": r.cycle.questions,
            "employee_id": str(r.employee_id), "employee": r.employee.full_name, "relation": relation,
            "self_answers": r.self_answers, "self_rating": r.self_rating, "self_done": r.self_done_at is not None,
            "manager_answers": r.manager_answers if show_manager else None,
            "manager_rating": r.manager_rating if show_manager else None,
            "manager_done": r.manager_done_at is not None, "manager_name": r.manager_name if show_manager else None}


@router.get("/employees/{employee_id}/reviews")
def employee_reviews(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee, relation = access(db, person, employee_id)
    rows = db.scalars(select(Review).join(ReviewCycle).where(Review.employee_id == employee.id)
                      .order_by(ReviewCycle.created_at.desc()))
    return [review_out(r, relation) for r in rows]


class AnswersIn(BaseModel):
    answers: list[str] = Field(max_length=20)
    rating: int = Field(ge=1, le=5)
    submit: bool = False  # False: save a draft

    @field_validator("answers")
    @classmethod
    def _answers(cls, v: list[str]) -> list[str]:
        return [a.strip()[:4000] for a in v]


@router.put("/reviews/{review_id}")
def answer_review(review_id: uuid.UUID, data: AnswersIn, person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    r = db.scalar(select(Review).where(Review.id == review_id, Review.org_id == person.org_id))
    if r is None:
        raise problem(404, "not_found")
    _, relation = access(db, person, r.employee_id)
    if r.cycle.status != "open":
        raise problem(409, "cycle_closed")
    answers = (data.answers + [""] * len(r.cycle.questions))[:len(r.cycle.questions)]
    if relation == "self":
        if r.self_done_at is not None:
            raise problem(409, "already_submitted")
        r.self_answers, r.self_rating = answers, data.rating
        if data.submit:
            r.self_done_at = utcnow()
    else:
        if r.manager_done_at is not None:
            raise problem(409, "already_submitted")
        r.manager_answers, r.manager_rating, r.manager_name = answers, data.rating, who(person)
        if data.submit:
            r.manager_done_at = utcnow()
    db.commit()
    return review_out(r, relation)


# ---------- training ----------

class CourseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    valid_months: int | None = Field(default=None, ge=1, le=240)
    is_active: bool = True


def course_out(c: Course) -> dict:
    return {"id": str(c.id), "name": c.name, "description": c.description, "valid_months": c.valid_months,
            "is_active": c.is_active}


@router.get("/courses")
def list_courses(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return [course_out(c) for c in db.scalars(select(Course).where(Course.org_id == person.org_id).order_by(Course.name))]


@router.post("/courses", status_code=201)
def create_course(data: CourseIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if db.scalar(select(Course.id).where(Course.org_id == person.org_id, Course.name == data.name.strip())):
        raise problem(409, "name_taken", "name")
    c = Course(org_id=person.org_id, name=data.name.strip(), description=clean(data.description),
               valid_months=data.valid_months, is_active=data.is_active)
    db.add(c)
    db.commit()
    return course_out(c)


@router.put("/courses/{course_id}")
def update_course(course_id: uuid.UUID, data: CourseIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    c = db.scalar(select(Course).where(Course.id == course_id, Course.org_id == person.org_id))
    if c is None:
        raise problem(404, "not_found")
    c.name, c.description, c.valid_months, c.is_active = data.name.strip(), clean(data.description), data.valid_months, data.is_active
    db.commit()
    return course_out(c)


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return date(year, month, 28)


def training_out(t: Training) -> dict:
    now = today()
    return {"id": str(t.id), "employee_id": str(t.employee_id), "employee": t.employee.full_name,
            "course_id": str(t.course_id), "course": t.course.name, "completed_on": t.completed_on.isoformat(),
            "expires_on": t.expires_on.isoformat() if t.expires_on else None, "note": t.note,
            "expired": t.expires_on is not None and t.expires_on < now,
            "expiring": t.expires_on is not None and now <= t.expires_on <= date.fromordinal(now.toordinal() + 30)}


class TrainingIn(BaseModel):
    course_id: uuid.UUID
    completed_on: date
    note: str | None = Field(default=None, max_length=300)


@router.get("/employees/{employee_id}/trainings")
def employee_trainings(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee, _ = access(db, person, employee_id)
    rows = db.scalars(select(Training).where(Training.employee_id == employee.id).order_by(Training.completed_on.desc()))
    return [training_out(t) for t in rows]


@router.post("/employees/{employee_id}/trainings", status_code=201)
def add_training(employee_id: uuid.UUID, data: TrainingIn, person: Person = Depends(manager),
                 db: Session = Depends(tenant_db)):
    employee = get_employee(db, person, employee_id)
    course = db.scalar(select(Course).where(Course.id == data.course_id, Course.org_id == person.org_id))
    if course is None:
        raise problem(404, "not_found", "course_id")
    if data.completed_on > today():
        raise problem(422, "future_day", "completed_on")
    t = Training(org_id=person.org_id, employee_id=employee.id, course_id=course.id, completed_on=data.completed_on,
                 expires_on=add_months(data.completed_on, course.valid_months) if course.valid_months else None,
                 note=clean(data.note), user_name=who(person))
    db.add(t)
    db.commit()
    db.refresh(t)
    return training_out(t)


@router.get("/trainings/expiring")
def expiring(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The latest training of each person and course that has expired or expires within 30 days."""
    latest: dict = {}
    for t in db.scalars(select(Training).join(Employee).where(Training.org_id == person.org_id, Employee.status == "active")
                        .order_by(Training.completed_on)):
        latest[(t.employee_id, t.course_id)] = t
    out = [training_out(t) for t in latest.values() if t.expires_on is not None]
    return sorted((t for t in out if t["expired"] or t["expiring"]), key=lambda t: t["expires_on"])
