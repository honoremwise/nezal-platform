"""Staff surveys with their own questions (employee satisfaction, pulse, eNPS...) and their results.

Answers are anonymous: a response carries a one-way code (so each person answers once), the day,
and - only when the survey asks for it - the department's name. Results appear from 3 answers,
and a department's results from 3 answers in that department, so nobody's answers can be picked out.
"""

import hashlib
import hmac
import random
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import richtext
from ..auth import Person, current_person, manager
from ..config import get_settings
from ..models import Employee, Survey, SurveyResponse, utcnow
from .api import clean, my_employee, problem, rich, tenant_db, today, who

router = APIRouter(prefix="/api")

MIN_GROUP = 3
QuestionType = Literal["scale", "nps", "yes_no", "choice", "multi", "text"]
SCORED = ("scale", "nps", "yes_no")


# ---------- ready-made questionnaires ----------

def _q(i, kind, text, options=(), required=True):
    return {"id": f"q{i}", "type": kind, "text": text, "options": list(options), "required": required}


TEMPLATES = {
    "satisfaction": {
        "title": "Employee satisfaction survey",
        "description": "Tell us honestly how work is going. Your answers are anonymous.",
        "questions": [
            _q(1, "scale", "Overall, I am satisfied with my job."),
            _q(2, "scale", "I understand what is expected of me at work."),
            _q(3, "scale", "My manager supports me and gives useful feedback."),
            _q(4, "scale", "I have the tools and equipment I need to do my job well."),
            _q(5, "scale", "My workload is reasonable."),
            _q(6, "scale", "I am paid fairly for the work I do."),
            _q(7, "scale", "I have opportunities to learn and grow here."),
            _q(8, "scale", "My work is recognised and appreciated."),
            _q(9, "scale", "I get on well and work well with my colleagues."),
            _q(10, "yes_no", "Do you see yourself still working here in a year?"),
            _q(11, "nps", "How likely are you to recommend working here to a friend?"),
            _q(12, "multi", "What would improve your work life most?",
               ["Pay and benefits", "Training", "Working hours", "Equipment", "Communication", "Recognition",
                "Teamwork"], required=False),
            _q(13, "text", "What is one thing we should start, stop or keep doing?", required=False),
        ],
    },
    "pulse": {
        "title": "Monthly pulse",
        "description": "Three quick questions, under a minute.",
        "questions": [
            _q(1, "scale", "How was your work this month?"),
            _q(2, "choice", "How is your workload?", ["Too little", "About right", "Too much"]),
            _q(3, "text", "Anything we should know?", required=False),
        ],
    },
    "enps": {
        "title": "Employee Net Promoter Score",
        "description": "",
        "questions": [
            _q(1, "nps", "How likely are you to recommend working here to a friend?"),
            _q(2, "text", "What is the main reason for your score?", required=False),
        ],
    },
}


# ---------- input ----------

class QuestionIn(BaseModel):
    id: str | None = Field(default=None, max_length=12)
    type: QuestionType
    text: str = Field(min_length=1, max_length=300)
    options: list[str] = Field(default_factory=list, max_length=12)
    required: bool = True

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v

    @model_validator(mode="after")
    def _options(self):
        self.options = [o.strip()[:80] for o in self.options if o.strip()]
        if self.type in ("choice", "multi"):
            if len(self.options) < 2 or len({o.lower() for o in self.options}) != len(self.options):
                raise ValueError("options")
        else:
            self.options = []
        return self


class SurveyIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=6_000_000)  # formatted text (pictures inside)
    questions: list[QuestionIn] = Field(min_length=1, max_length=40)
    by_department: bool = False
    closes_on: date | None = None

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _questions(items: list[QuestionIn]) -> list[dict]:
    """Every question gets a short id that stays the same while the draft is edited."""
    used, out = set(), []
    for q in items:
        if q.id and q.id not in used:
            used.add(q.id)
    n = 0
    for q in items:
        qid = q.id if q.id and q.id not in {x["id"] for x in out} else None
        while qid is None:
            n += 1
            if f"q{n}" not in used:
                qid = f"q{n}"
                used.add(qid)
        out.append({"id": qid, "type": q.type, "text": q.text, "options": q.options, "required": q.required})
    return out


# ---------- helpers ----------

def _voter(person: Person, survey_id: uuid.UUID) -> str:
    """The same for the same person and survey, impossible to turn back into who they are."""
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{survey_id}:{person.user_id}".encode(), hashlib.sha256).hexdigest()


def _get(db: Session, person: Person, survey_id: uuid.UUID, lock: bool = False) -> Survey:
    q = select(Survey).where(Survey.id == survey_id, Survey.org_id == person.org_id)
    s = db.scalar(q.with_for_update() if lock else q)
    if s is None or (not person.can_manage and s.status == "draft"):
        raise problem(404, "not_found")
    if s.status == "open" and s.closes_on and s.closes_on < today():
        s.status, s.closed_at = "closed", utcnow()  # its closing day has passed
        db.commit()
    return s


def _count(db: Session, s: Survey) -> int:
    return int(db.scalar(select(func.count()).select_from(SurveyResponse).where(SurveyResponse.survey_id == s.id)) or 0)


def survey_out(db: Session, s: Survey, person: Person, full: bool = True) -> dict:
    data = {"id": str(s.id), "title": s.title, "description": richtext.show(s.description), "status": s.status,
            "by_department": s.by_department, "closes_on": s.closes_on.isoformat() if s.closes_on else None,
            "opened_at": s.opened_at.isoformat() if s.opened_at else None,
            "closed_at": s.closed_at.isoformat() if s.closed_at else None, "created_at": s.created_at.isoformat(),
            "user_name": s.user_name, "question_count": len(s.questions),
            "answered": db.scalar(select(SurveyResponse.id).where(SurveyResponse.survey_id == s.id,
                                                                  SurveyResponse.voter == _voter(person, s.id))) is not None}
    if full:
        data["questions"] = s.questions
    if person.can_manage:
        data["responses"] = _count(db, s)
    return data


# ---------- managing surveys ----------

@router.get("/surveys/templates")
def templates(person: Person = Depends(manager)):
    return [{"key": k, **v} for k, v in TEMPLATES.items()]


@router.get("/surveys")
def list_surveys(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Survey).where(Survey.org_id == person.org_id).order_by(Survey.created_at.desc()).limit(50)).all()
    out = []
    for s in rows:
        if s.status == "open" and s.closes_on and s.closes_on < today():
            s.status, s.closed_at = "closed", utcnow()
        if person.can_manage or s.status == "open":
            out.append(s)
    db.commit()
    return [survey_out(db, s, person, full=False) for s in out]


@router.post("/surveys", status_code=201)
def create_survey(data: SurveyIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = Survey(org_id=person.org_id, title=data.title, description=rich(data.description, 1000, "description"),
               questions=_questions(data.questions), status="draft", by_department=data.by_department,
               closes_on=data.closes_on, user_name=who(person))
    db.add(s)
    db.commit()
    return survey_out(db, s, person)


@router.get("/surveys/{survey_id}")
def get_survey(survey_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return survey_out(db, _get(db, person, survey_id), person)


@router.put("/surveys/{survey_id}")
def update_survey(survey_id: uuid.UUID, data: SurveyIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, survey_id, lock=True)
    if s.status == "draft":
        s.title, s.description, s.questions = data.title, rich(data.description, 1000, "description"), _questions(data.questions)
        s.by_department = data.by_department
    elif s.status == "open":
        # Once people answer, the questions stay as they were; only the closing day can move.
        pass
    else:
        raise problem(409, "survey_closed")
    if data.closes_on and data.closes_on < today():
        raise problem(422, "date_in_past", "closes_on")
    s.closes_on = data.closes_on
    db.commit()
    return survey_out(db, s, person)


@router.post("/surveys/{survey_id}/open")
def open_survey(survey_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, survey_id, lock=True)
    if s.status != "draft":
        raise problem(409, "survey_not_draft")
    if s.closes_on and s.closes_on < today():
        raise problem(422, "date_in_past", "closes_on")
    s.status, s.opened_at = "open", utcnow()
    db.commit()
    return survey_out(db, s, person)


@router.post("/surveys/{survey_id}/close")
def close_survey(survey_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, survey_id, lock=True)
    if s.status == "open":
        s.status, s.closed_at = "closed", utcnow()
        db.commit()
    return survey_out(db, s, person)


@router.delete("/surveys/{survey_id}", status_code=204)
def delete_survey(survey_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, survey_id, lock=True)
    if s.status != "draft":
        raise problem(409, "survey_not_draft")  # answers are kept
    db.delete(s)
    db.commit()


# ---------- answering ----------

class AnswerIn(BaseModel):
    answers: dict[str, int | bool | str | list[str] | None]


def _check(question: dict, value):
    """The answer in its stored form, or raise. None means not answered."""
    kind = question["type"]
    if value in (None, "", []):
        return None
    if kind == "scale" and isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 5:
        return value
    if kind == "nps" and isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 10:
        return value
    if kind == "yes_no" and isinstance(value, bool):
        return value
    if kind == "choice" and isinstance(value, str) and value in question["options"]:
        return value
    if kind == "multi" and isinstance(value, list) and value and all(v in question["options"] for v in value):
        return sorted(set(value), key=question["options"].index)
    if kind == "text" and isinstance(value, str):
        return value.strip()[:2000] or None
    raise problem(422, "bad_answer", question["id"])


@router.post("/surveys/{survey_id}/answer", status_code=201)
def answer_survey(survey_id: uuid.UUID, data: AnswerIn, person: Person = Depends(current_person),
                  db: Session = Depends(tenant_db)):
    s = _get(db, person, survey_id)
    if s.status != "open":
        raise problem(409, "survey_closed")
    answers = {}
    for q in s.questions:
        value = _check(q, data.answers.get(q["id"]))
        if value is None:
            if q["required"]:
                raise problem(422, "answer_required", q["id"])
            continue
        answers[q["id"]] = value
    department = None
    if s.by_department:
        e = my_employee(db, person)
        department = e.department.name if e is not None and e.department is not None else None
    db.add(SurveyResponse(org_id=person.org_id, survey_id=s.id, voter=_voter(person, s.id), answers=answers,
                          department=department, day=today()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise problem(409, "already_answered") from None
    return {"ok": True}


# ---------- results ----------

def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _question_result(q: dict, values: list) -> dict:
    kind, n = q["type"], len(values)
    out = {"id": q["id"], "type": kind, "text": q["text"], "answered": n}
    if kind == "scale":
        out["distribution"] = [values.count(i) for i in range(1, 6)]
        out["average"] = _mean(values)
        out["favourable"] = round(100 * sum(1 for v in values if v >= 4) / n) if n else None
        out["unfavourable"] = round(100 * sum(1 for v in values if v <= 2) / n) if n else None
    elif kind == "nps":
        out["distribution"] = [values.count(i) for i in range(11)]
        out["average"] = _mean(values)
        if n:
            promoters, detractors = sum(1 for v in values if v >= 9), sum(1 for v in values if v <= 6)
            out.update(promoters=round(100 * promoters / n), detractors=round(100 * detractors / n),
                       passives=round(100 * (n - promoters - detractors) / n),
                       score=round(100 * (promoters - detractors) / n))
    elif kind == "yes_no":
        yes = sum(1 for v in values if v is True)
        out.update(yes=yes, no=n - yes, yes_percent=round(100 * yes / n) if n else None)
    elif kind in ("choice", "multi"):
        counts = {o: 0 for o in q["options"]}
        for v in values:
            for o in (v if kind == "multi" else [v]):
                if o in counts:
                    counts[o] += 1
        out["options"] = [{"option": o, "count": c, "percent": round(100 * c / n) if n else 0} for o, c in counts.items()]
    else:
        texts = [v for v in values if isinstance(v, str)]
        random.shuffle(texts)  # no order that could hint at who wrote what
        out["texts"] = texts
    return out


def _index(results: list[dict]) -> float | None:
    """Satisfaction index 0-100: the average of the 1-5 questions, as a percentage of the way from 1 to 5."""
    averages = [r["average"] for r in results if r["type"] == "scale" and r.get("average") is not None]
    return round(100 * (sum(averages) / len(averages) - 1) / 4) if averages else None


def _summary(s: Survey, rows: list[SurveyResponse]) -> dict:
    results = [_question_result(q, [r.answers[q["id"]] for r in rows if q["id"] in r.answers]) for q in s.questions]
    nps = next((r for r in results if r["type"] == "nps" and r.get("score") is not None), None)
    return {"results": results, "index": _index(results), "enps": nps["score"] if nps else None}


@router.get("/surveys/{survey_id}/results")
def survey_results(survey_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _get(db, person, survey_id)
    rows = db.scalars(select(SurveyResponse).where(SurveyResponse.survey_id == s.id)).all()
    staff = int(db.scalar(select(func.count()).select_from(Employee).where(
        Employee.org_id == person.org_id, Employee.status == "active")) or 0)
    out = {"survey": survey_out(db, s, person), "responses": len(rows), "staff": staff,
           "response_rate": round(100 * len(rows) / staff) if staff else None, "min_group": MIN_GROUP,
           "by_day": [], "too_few": len(rows) < MIN_GROUP}
    days: dict[str, int] = {}
    for r in rows:
        days[r.day.isoformat()] = days.get(r.day.isoformat(), 0) + 1
    out["by_day"] = [{"day": d, "responses": n} for d, n in sorted(days.items())]
    if out["too_few"]:
        return out
    out.update(_summary(s, rows))

    # By department: only departments with enough answers; the rest are counted together.
    if s.by_department:
        groups: dict[str, list[SurveyResponse]] = {}
        for r in rows:
            groups.setdefault(r.department or "", []).append(r)
        departments, hidden = [], 0
        scale_ids = [q for q in s.questions if q["type"] in ("scale", "nps")]
        for name, members in sorted(groups.items()):
            if len(members) < MIN_GROUP or not name:
                hidden += len(members)
                continue
            summary = _summary(s, members)
            departments.append({"department": name, "responses": len(members), "index": summary["index"],
                                "enps": summary["enps"],
                                "averages": {q["id"]: next(x["average"] for x in summary["results"] if x["id"] == q["id"])
                                             for q in scale_ids}})
        out["departments"], out["departments_hidden"] = departments, hidden

    # Compared with the survey before: the same questions (same wording) and the overall figures.
    history = []
    earlier = db.scalars(select(Survey).where(Survey.org_id == person.org_id, Survey.status != "draft",
                                              Survey.id != s.id).order_by(Survey.opened_at.desc()).limit(12)).all()
    for other in [s, *earlier]:
        answers = rows if other.id == s.id else db.scalars(
            select(SurveyResponse).where(SurveyResponse.survey_id == other.id)).all()
        if len(answers) < MIN_GROUP:
            continue
        summary = _summary(other, answers) if other.id != s.id else out
        moment = other.opened_at or other.created_at
        history.append({"id": str(other.id), "title": other.title, "date": moment.date().isoformat(),
                        "responses": len(answers), "index": summary["index"], "enps": summary["enps"],
                        "_summary": summary, "_at": moment})
    history.sort(key=lambda h: h["_at"])
    mine = next(i for i, h in enumerate(history) if h["id"] == str(s.id))
    previous = next((h for h in reversed(history[:mine]) if h["index"] is not None or h["enps"] is not None), None)
    if previous is not None:
        before = {r["text"].strip().lower(): r for r in previous["_summary"]["results"]}
        for r in out["results"]:
            old = before.get(r["text"].strip().lower())
            if old and old["type"] == r["type"]:
                key = "score" if r["type"] == "nps" else "average" if r["type"] == "scale" else "yes_percent"
                if r.get(key) is not None and old.get(key) is not None:
                    r["previous"] = old[key]
        out["previous"] = {"title": previous["title"], "date": previous["date"], "index": previous["index"],
                           "enps": previous["enps"]}
    out["history"] = [{k: v for k, v in h.items() if not k.startswith("_")} for h in history[-8:]]
    return out
