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

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import richtext
from .. import notify
from ..auth import Person, current_person, manager
from ..models import Business, Course, Employee, Goal, GoalComment, GoalMilestone, Review, ReviewCycle, Training, utcnow
from .api import clean, my_employee, problem, rich, tenant_db, today, who
from .employees import get_employee

router = APIRouter(prefix="/api")


def reports_of(db: Session, mine: Employee | None) -> set[uuid.UUID]:
    """Everyone below this person in the reporting lines."""
    if mine is None:
        return set()
    found: set = set()
    from ..models import Department, HrRole
    from .api import below

    led = set(db.scalars(select(Department.id).where(Department.org_id == mine.org_id, Department.head_id == mine.id)))
    if mine.email:  # a department head (named on the department, or given the role) leads everyone in it
        heads = db.scalar(select(HrRole.department_ids).where(HrRole.org_id == mine.org_id, HrRole.email == mine.email.lower(),
                                                              HrRole.role == "department_head"))
        led.update(uuid.UUID(d) for d in heads or [])
    if led:
        found.update(db.scalars(select(Employee.id).where(Employee.org_id == mine.org_id, Employee.status == "active",
                                                          Employee.department_id.in_(below(db, mine.org_id, led)),
                                                          Employee.id != mine.id)))
    todo = [mine.id, *found]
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
    description: str | None = Field(default=None, max_length=6_000_000)  # formatted text (pictures inside)
    due_date: date | None = None
    progress: int = Field(default=0, ge=0, le=100)
    status: str = Field(default="open", pattern="^(open|done|dropped)$")
    parent_id: uuid.UUID | None = None  # the team or company goal it helps reach
    milestones: list[str] | None = Field(default=None, max_length=30)  # only when creating

    @field_validator("title")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def goal_out(g: Goal, relation: str | None = None, full: bool = False) -> dict:
    data = {"id": str(g.id), "employee_id": str(g.employee_id), "employee": g.employee.full_name, "title": g.title,
            "description": richtext.show(g.description), "due_date": g.due_date.isoformat() if g.due_date else None,
            "progress": g.progress, "status": g.status, "user_name": g.user_name,
            "overdue": g.status == "open" and g.due_date is not None and g.due_date < today(),
            "parent_id": str(g.parent_id) if g.parent_id else None,
            "milestones_done": sum(1 for m in g.milestones if m.done_on), "milestones_total": len(g.milestones),
            "comments": len(g.comments), "rating": g.rating, "evaluation": g.evaluation, "evaluated_by": g.evaluated_by,
            "evaluated_at": g.evaluated_at.isoformat() if g.evaluated_at else None, "relation": relation,
            "department": g.employee.department.name if g.employee.department else None}
    if full:
        data["milestones"] = [{"id": str(m.id), "title": m.title, "done_on": m.done_on.isoformat() if m.done_on else None}
                              for m in g.milestones]
        data["comment_list"] = [{"id": str(c.id), "author": c.author, "text": c.text, "created_at": c.created_at.isoformat()}
                                for c in g.comments]
    return data


def _progress_from_steps(g: Goal) -> None:
    if g.milestones:
        g.progress = round(100 * sum(1 for m in g.milestones if m.done_on) / len(g.milestones))
        if g.progress == 100 and g.status == "open":
            g.status = "done"


def _parent(db: Session, person: Person, g: Goal | None, parent_id: uuid.UUID | None) -> uuid.UUID | None:
    if parent_id is None:
        return None
    parent = db.scalar(select(Goal).where(Goal.id == parent_id, Goal.org_id == person.org_id))
    if parent is None or (g is not None and parent.id == g.id):
        raise problem(422, "invalid", "parent_id")
    node = parent  # no circles
    while node is not None and g is not None:
        if node.parent_id == g.id:
            raise problem(422, "invalid", "parent_id")
        node = db.get(Goal, node.parent_id) if node.parent_id else None
    return parent.id


def visible_employee_ids(db: Session, person: Person) -> set[uuid.UUID] | None:
    """None: everyone (HR). Otherwise me and the people below me."""
    if person.can_manage:
        return None
    mine = my_employee(db, person)
    return ({mine.id} if mine else set()) | reports_of(db, mine)


@router.get("/goals")
def all_goals(status: str | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Goals I can see: everyone's for HR, my team's and mine for a line manager, mine for staff."""
    query = select(Goal).join(Employee).where(Goal.org_id == person.org_id)
    ids = visible_employee_ids(db, person)
    if ids is not None:
        query = query.where(Goal.employee_id.in_(ids or {uuid.uuid4()}))
    if status in ("open", "done", "dropped"):
        query = query.where(Goal.status == status)
    rows = db.scalars(query.order_by(Employee.first_name, Goal.due_date)).all()
    return [goal_out(g) for g in rows]


@router.get("/goals/{goal_id}")
def goal_detail(goal_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _, relation = access(db, person, g.employee_id)
    data = goal_out(g, relation, full=True)
    if g.parent_id:
        parent = db.get(Goal, g.parent_id)
        data["parent"] = {"id": str(parent.id), "title": parent.title, "employee": parent.employee.full_name} if parent else None
    ids = visible_employee_ids(db, person)
    children = db.scalars(select(Goal).where(Goal.parent_id == g.id)).all()
    data["aligned"] = [goal_out(c) for c in children if ids is None or c.employee_id in ids]
    return data


@router.get("/employees/{employee_id}/goals")
def list_goals(employee_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee, relation = access(db, person, employee_id)
    rows = db.scalars(select(Goal).where(Goal.employee_id == employee.id).order_by(Goal.status, Goal.due_date))
    return [goal_out(g, relation) for g in rows]


@router.post("/employees/{employee_id}/goals", status_code=201)
def add_goal(employee_id: uuid.UUID, data: GoalIn, person: Person = Depends(current_person),
             db: Session = Depends(tenant_db)):
    employee, relation = access(db, person, employee_id)  # people may set their own goals too
    g = Goal(org_id=person.org_id, employee_id=employee.id, title=data.title, description=rich(data.description, 2000, "description"),
             due_date=data.due_date, progress=data.progress, status=data.status, user_name=who(person),
             parent_id=_parent(db, person, None, data.parent_id))
    for i, title in enumerate(t.strip()[:160] for t in data.milestones or [] if t.strip()):
        g.milestones.append(GoalMilestone(org_id=person.org_id, title=title, position=i))
    _progress_from_steps(g)
    db.add(g)
    db.commit()
    db.refresh(g)
    return goal_out(g, relation, full=True)


def _goal(db: Session, person: Person, goal_id: uuid.UUID) -> Goal:
    g = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.org_id == person.org_id))
    if g is None:
        raise problem(404, "not_found")
    return g


@router.put("/goals/{goal_id}")
def update_goal(goal_id: uuid.UUID, data: GoalIn, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _, relation = access(db, person, g.employee_id)
    g.title, g.description, g.due_date = data.title, rich(data.description, 2000, "description"), data.due_date
    g.progress, g.status = data.progress, data.status
    g.parent_id = _parent(db, person, g, data.parent_id)
    _progress_from_steps(g)
    db.commit()
    return goal_out(g, relation, full=True)


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _, relation = access(db, person, g.employee_id)
    if g.rating is not None and relation == "self":
        raise problem(409, "goal_evaluated")
    db.delete(g)
    db.commit()
    return Response(status_code=204)


class MilestoneIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)


@router.post("/goals/{goal_id}/milestones", status_code=201)
def add_milestone(goal_id: uuid.UUID, data: MilestoneIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _, relation = access(db, person, g.employee_id)
    g.milestones.append(GoalMilestone(org_id=person.org_id, title=data.title.strip(), position=len(g.milestones)))
    if g.status == "done":
        g.status = "open"
    _progress_from_steps(g)
    db.commit()
    return goal_out(g, relation, full=True)


class MilestoneDoneIn(BaseModel):
    done: bool


def _milestone(db: Session, person: Person, milestone_id: uuid.UUID) -> tuple[GoalMilestone, Goal, str]:
    m = db.scalar(select(GoalMilestone).where(GoalMilestone.id == milestone_id, GoalMilestone.org_id == person.org_id))
    if m is None:
        raise problem(404, "not_found")
    g = _goal(db, person, m.goal_id)
    _, relation = access(db, person, g.employee_id)
    return m, g, relation


@router.put("/milestones/{milestone_id}")
def tick_milestone(milestone_id: uuid.UUID, data: MilestoneDoneIn, person: Person = Depends(current_person),
                   db: Session = Depends(tenant_db)):
    m, g, relation = _milestone(db, person, milestone_id)
    m.done_on = today() if data.done else None
    if not data.done and g.status == "done":
        g.status = "open"
    _progress_from_steps(g)
    db.commit()
    return goal_out(g, relation, full=True)


@router.delete("/milestones/{milestone_id}")
def delete_milestone(milestone_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    m, g, relation = _milestone(db, person, milestone_id)
    g.milestones.remove(m)
    _progress_from_steps(g)
    db.commit()
    return goal_out(g, relation, full=True)


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/goals/{goal_id}/comments", status_code=201)
def comment_goal(goal_id: uuid.UUID, data: CommentIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _goal(db, person, goal_id)
    _, relation = access(db, person, g.employee_id)
    if not data.text.strip():
        raise problem(422, "required", "text")
    g.comments.append(GoalComment(org_id=person.org_id, author=who(person), text=data.text.strip()))
    db.commit()
    return goal_out(g, relation, full=True)


class EvaluationIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    evaluation: str | None = Field(default=None, max_length=2000)


@router.put("/goals/{goal_id}/evaluation")
def evaluate_goal(goal_id: uuid.UUID, data: EvaluationIn, person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    """The manager (or HR) rates how well the goal was reached; people do not rate their own goals."""
    g = _goal(db, person, goal_id)
    _, relation = access(db, person, g.employee_id)
    if relation == "self":
        raise problem(403, "forbidden")
    g.rating, g.evaluation, g.evaluated_by, g.evaluated_at = data.rating, clean(data.evaluation), who(person), utcnow()
    emp = g.employee
    notify.queue(db, person.org_id, emp.email, f"Your goal was evaluated: {g.title}",
                 f"Hello {emp.first_name},\n\n{who(person)} evaluated your goal \"{g.title}\": {data.rating}/5."
                 + (f"\n\n{g.evaluation}" if g.evaluation else "")
                 + f"\n\n{notify.link(db.get(Business, person.org_id).slug, f'/goals/{g.id}')}", "goal_evaluated",
                 f"goal-eval:{g.id}:{g.evaluated_at.isoformat()}")
    db.commit()
    return goal_out(g, relation, full=True)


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
    business = db.get(Business, person.org_id)
    due = f" Please finish it by {c.due_date:%d %b %Y}." if c.due_date else ""
    for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.status == "active")):
        db.add(Review(org_id=person.org_id, cycle_id=c.id, employee_id=e.id))
        notify.queue(db, person.org_id, e.email, f"Your review is open: {c.name}",
                     f"Hello {e.first_name},\n\nThe review \"{c.name}\" has started. Answer the questions about your work, "
                     f"then your manager adds theirs.{due}\n\nOpen it here: {notify.link(business.slug, '/')}",
                     "review_open", f"review-open:{c.id}:{e.id}")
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
            emp, slug = r.employee, db.get(Business, person.org_id).slug
            hr = notify.to_hr(db, person.org_id)
            for to in notify.manager_or_hr(db, emp):
                notify.queue(db, person.org_id, to, f"{emp.full_name} finished their part of {r.cycle.name}",
                             f"{emp.full_name} answered their review \"{r.cycle.name}\". Add the manager's part here: "
                             f"{notify.link(slug, f'/employees/{emp.id}' if to == hr else '/my-team')}",
                             "review_self_done", f"review-self-done:{r.id}:{to}")
    else:
        if r.manager_done_at is not None:
            raise problem(409, "already_submitted")
        r.manager_answers, r.manager_rating, r.manager_name = answers, data.rating, who(person)
        if data.submit:
            r.manager_done_at = utcnow()
    db.commit()
    return review_out(r, relation)


# ---------- training ----------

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
