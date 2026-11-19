"""360 feedback: colleagues answer a few questions about one person.

Asked by HR, by the person's line manager, or by the person themselves (for their own growth). Givers are
chosen with how they relate to the person (manager, peer, someone they lead, themselves, other).

Anonymous feedback (the default) never shows who wrote what, to anyone, HR included: answers are shown per
question in a mixed order, and only once at least MIN_ANONYMOUS people (other than the person and their
manager) have answered, so nobody can be singled out. The person's own answers and their manager's are shown
as such. The person sees the result when it is closed and shared with them (always, when they asked it).
"""

import random
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify
from ..auth import Person, current_person
from ..models import Business, Employee, FeedbackGiver, FeedbackRequest, utcnow
from .api import clean, my_employee, problem, tenant_db, today, who
from .growth import reports_of

router = APIRouter(prefix="/api")
MIN_ANONYMOUS = 3
DEFAULT_QUESTIONS = ["What does this person do well?", "What could they do better or differently?", "Anything else to share?"]


def _relation(db: Session, person: Person, subject: Employee) -> str | None:
    mine = my_employee(db, person)
    if mine is not None and mine.id == subject.id:
        return "self"
    if person.can_manage:
        return "hr"
    if subject.id in reports_of(db, mine):
        return "manager"
    return None


class GiverIn(BaseModel):
    employee_id: uuid.UUID
    relation: Literal["manager", "peer", "report", "self", "other"] = "peer"


class RequestIn(BaseModel):
    subject_id: uuid.UUID
    questions: list[str] = Field(default_factory=lambda: list(DEFAULT_QUESTIONS), max_length=15)
    with_rating: bool = True
    message: str | None = Field(default=None, max_length=1000)
    due_date: date | None = None
    anonymous: bool = True
    share_with_subject: bool = False
    givers: list[GiverIn] = Field(min_length=1, max_length=50)

    @field_validator("questions")
    @classmethod
    def _questions(cls, v: list[str]) -> list[str]:
        v = [q.strip()[:300] for q in v if q.strip()]
        if not v:
            raise ValueError("required")
        return v


def _results(r: FeedbackRequest) -> dict:
    done = [g for g in r.givers if g.status == "done"]
    others = [g for g in done if g.relation not in ("self", "manager")]
    hidden = r.anonymous and len(others) < MIN_ANONYMOUS
    groups: dict[str, list] = {}
    for g in done:
        key = "self" if g.relation == "self" else ("manager" if g.relation == "manager" else "others")
        groups.setdefault(key, []).append(g)
    per_question = []
    for i, q in enumerate(r.questions):
        answers = []
        for key, items in groups.items():
            if r.anonymous and key == "others" and hidden:
                continue
            for g in items:
                text = (g.answers or [""] * len(r.questions))[i] if g.answers and i < len(g.answers) else ""
                if text:
                    answers.append({"text": text, "group": key, "by": None if r.anonymous and key == "others" else g.employee.full_name})
        if r.anonymous:
            random.Random(f"{r.id}:{i}").shuffle(answers)  # same order each time, unrelated to who answered
        per_question.append({"question": q, "answers": answers})
    ratings = {}
    for key, items in groups.items():
        values = [g.rating for g in items if g.rating]
        if values and not (r.anonymous and key == "others" and hidden):
            ratings[key] = {"average": round(sum(values) / len(values), 1), "count": len(values)}
    return {"answered": len(done), "asked": len(r.givers), "hidden_until": MIN_ANONYMOUS if hidden else None,
            "questions": per_question, "ratings": ratings}


def request_out(db: Session, r: FeedbackRequest, relation: str | None, results: bool = False) -> dict:
    data = {"id": str(r.id), "subject_id": str(r.subject_id), "subject": r.subject.full_name, "questions": r.questions,
            "with_rating": r.with_rating, "message": r.message, "due_date": r.due_date.isoformat() if r.due_date else None,
            "anonymous": r.anonymous, "share_with_subject": r.share_with_subject, "status": r.status,
            "requested_by": r.requested_by, "created_at": r.created_at.isoformat(), "relation": relation,
            "answered": sum(1 for g in r.givers if g.status == "done"), "asked": len(r.givers)}
    if relation in ("hr", "manager", "asker"):
        data["givers"] = [{"id": str(g.id), "employee_id": str(g.employee_id), "employee": g.employee.full_name, "relation": g.relation,
                           "status": g.status} for g in r.givers]
    if results:
        data["results"] = _results(r)
    return data


def _get(db: Session, person: Person, request_id: uuid.UUID) -> tuple[FeedbackRequest, str]:
    r = db.scalar(select(FeedbackRequest).where(FeedbackRequest.id == request_id, FeedbackRequest.org_id == person.org_id))
    if r is None:
        raise problem(404, "not_found")
    relation = _relation(db, person, r.subject)
    if relation is None and str(person.user_id) != r.requested_by_id:
        raise problem(404, "not_found")
    return r, relation or "asker"


def _invite(db: Session, r: FeedbackRequest, g: FeedbackGiver) -> None:
    slug = db.get(Business, r.org_id).slug
    e = g.employee
    about = "yourself" if g.relation == "self" else r.subject.full_name
    due = f" Please answer by {r.due_date:%d %b %Y}." if r.due_date else ""
    note = " Your answers are anonymous." if r.anonymous and g.relation not in ("self", "manager") else ""
    notify.queue(db, r.org_id, e.email, f"Feedback asked: about {about}",
                 f"Hello {e.first_name},\n\n{r.requested_by} asks for your feedback about {about}.{due}{note}"
                 + (f"\n\n{r.message}" if r.message else "") + f"\n\nAnswer here: {notify.link(slug, '/my-feedback')}",
                 "feedback_asked", f"feedback-ask:{g.id}")


@router.post("/feedback", status_code=201)
def ask(data: RequestIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    subject = db.scalar(select(Employee).where(Employee.id == data.subject_id, Employee.org_id == person.org_id))
    relation = None if subject is None else _relation(db, person, subject)
    if relation is None:
        raise problem(404, "not_found", "subject_id")
    r = FeedbackRequest(org_id=person.org_id, subject_id=subject.id, subject=subject, questions=data.questions,
                        with_rating=data.with_rating, message=clean(data.message), due_date=data.due_date, anonymous=data.anonymous,
                        share_with_subject=data.share_with_subject or relation == "self", status="open", requested_by=who(person),
                        requested_by_id=str(person.user_id))
    db.add(r)
    db.flush()
    _add_givers(db, person, r, data.givers)
    db.commit()
    return request_out(db, r, _relation(db, person, subject))


def _add_givers(db: Session, person: Person, r: FeedbackRequest, givers: list[GiverIn]) -> None:
    have = {g.employee_id for g in r.givers}
    for item in givers:
        e = db.scalar(select(Employee).where(Employee.id == item.employee_id, Employee.org_id == person.org_id, Employee.status == "active"))
        if e is None:
            raise problem(404, "not_found", "givers")
        relation = "self" if e.id == r.subject_id else item.relation
        if relation == "self" and item.employee_id != r.subject_id:
            relation = "peer"
        if e.id in have:
            continue
        g = FeedbackGiver(org_id=r.org_id, request_id=r.id, employee_id=e.id, employee=e, relation=relation, status="pending")
        r.givers.append(g)
        db.flush()
        _invite(db, r, g)
        have.add(e.id)


class MoreIn(BaseModel):
    givers: list[GiverIn] = Field(min_length=1, max_length=50)


@router.post("/feedback/{request_id}/givers")
def add_givers(request_id: uuid.UUID, data: MoreIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    r, relation = _get(db, person, request_id)
    if relation not in ("hr", "manager", "asker") and str(person.user_id) != r.requested_by_id:
        raise problem(403, "forbidden")
    if r.status != "open":
        raise problem(409, "feedback_closed")
    _add_givers(db, person, r, data.givers)
    db.commit()
    return request_out(db, r, relation, results=True)


@router.get("/feedback")
def list_requests(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Feedback about people I may see: everyone for HR, my team for a line manager, myself; and what I asked."""
    rows = db.scalars(select(FeedbackRequest).where(FeedbackRequest.org_id == person.org_id).order_by(FeedbackRequest.created_at.desc())).all()
    out = []
    for r in rows:
        relation = _relation(db, person, r.subject)
        if relation == "self" and not (r.share_with_subject and r.status == "closed") and str(person.user_id) != r.requested_by_id:
            continue
        if relation is None and str(person.user_id) != r.requested_by_id:
            continue
        out.append(request_out(db, r, relation or "asker"))
    return out


@router.get("/feedback/{request_id}")
def detail(request_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    r, relation = _get(db, person, request_id)
    if relation == "self" and not (r.share_with_subject and r.status == "closed"):
        # The person sees their own request's progress, and the answers once closed and shared.
        out = request_out(db, r, relation)
        out.pop("givers", None)
        return out
    return request_out(db, r, relation, results=True)


@router.post("/feedback/{request_id}/close")
def close(request_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    r, relation = _get(db, person, request_id)
    if relation not in ("hr", "manager") and str(person.user_id) != r.requested_by_id:
        raise problem(403, "forbidden")
    r.status = "closed"
    if r.share_with_subject:
        slug = db.get(Business, r.org_id).slug
        notify.queue(db, r.org_id, r.subject.email, "Your feedback is ready",
                     f"Hello {r.subject.first_name},\n\nThe feedback your colleagues gave you is ready to read.\n"
                     f"{notify.link(slug, '/my-feedback')}", "feedback_ready", f"feedback-ready:{r.id}")
    db.commit()
    return request_out(db, r, relation, results=True)


# ---------- answering ----------

def _mine(db: Session, person: Person, giver_id: uuid.UUID) -> FeedbackGiver:
    mine = my_employee(db, person)
    g = db.scalar(select(FeedbackGiver).where(FeedbackGiver.id == giver_id, FeedbackGiver.org_id == person.org_id))
    if g is None or mine is None or g.employee_id != mine.id:
        raise problem(404, "not_found")
    return g


@router.get("/me/feedback")
def to_answer(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Feedback I am asked to give, and feedback about me that is ready to read."""
    mine = my_employee(db, person)
    if mine is None:
        return {"to_give": [], "about_me": []}
    rows = db.scalars(select(FeedbackGiver).join(FeedbackRequest).where(FeedbackGiver.employee_id == mine.id)
                      .order_by(FeedbackRequest.created_at.desc())).all()
    give = [{"id": str(g.id), "request_id": str(g.request_id), "subject": g.request.subject.full_name, "relation": g.relation,
             "questions": g.request.questions, "with_rating": g.request.with_rating, "message": g.request.message,
             "due_date": g.request.due_date.isoformat() if g.request.due_date else None, "anonymous": g.request.anonymous,
             "status": g.status, "answers": g.answers, "rating": g.rating, "open": g.request.status == "open",
             "requested_by": g.request.requested_by} for g in rows]
    about = db.scalars(select(FeedbackRequest).where(FeedbackRequest.subject_id == mine.id, FeedbackRequest.status == "closed",
                                                     FeedbackRequest.share_with_subject.is_(True))
                       .order_by(FeedbackRequest.created_at.desc())).all()
    return {"to_give": give, "about_me": [request_out(db, r, "self", results=True) for r in about]}


class AnswerIn(BaseModel):
    answers: list[str] = Field(max_length=15)
    rating: int | None = Field(default=None, ge=1, le=5)
    submit: bool = False


@router.put("/me/feedback/{giver_id}")
def answer(giver_id: uuid.UUID, data: AnswerIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _mine(db, person, giver_id)
    r = g.request
    if r.status != "open":
        raise problem(409, "feedback_closed")
    if g.status != "pending":
        raise problem(409, "already_submitted")
    answers = ([a.strip()[:4000] for a in data.answers] + [""] * len(r.questions))[:len(r.questions)]
    if data.submit and not any(answers) and data.rating is None:
        raise problem(422, "required", "answers")
    if data.submit and r.with_rating and data.rating is None:
        raise problem(422, "required", "rating")
    g.answers, g.rating = answers, data.rating
    if data.submit:
        g.status, g.submitted_at = "done", utcnow()
    db.commit()
    return {"id": str(g.id), "status": g.status}


@router.post("/me/feedback/{giver_id}/decline")
def decline(giver_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    g = _mine(db, person, giver_id)
    if g.status != "pending":
        raise problem(409, "already_submitted")
    g.status = "declined"
    db.commit()
    return {"id": str(g.id), "status": g.status}


def due_reminders(db: Session, b: Business, now: date) -> int:
    n = 0
    rows = db.scalars(select(FeedbackGiver).join(FeedbackRequest).join(Employee, FeedbackGiver.employee_id == Employee.id).where(
        FeedbackGiver.org_id == b.id, FeedbackGiver.status == "pending", FeedbackRequest.status == "open",
        FeedbackRequest.due_date.is_not(None), Employee.status == "active")).all()
    for g in rows:
        left = (g.request.due_date - now).days
        if left in (2, 0):
            about = "yourself" if g.relation == "self" else g.request.subject.full_name
            n += notify.queue(db, b.id, g.employee.email, f"Reminder: feedback about {about}",
                              f"Hello {g.employee.first_name},\n\nYour feedback about {about} is due on {g.request.due_date:%d %b %Y}.\n"
                              f"{notify.link(b.slug, '/my-feedback')}", "feedback_reminder", f"feedback-due-{left}:{g.id}")
    return n
