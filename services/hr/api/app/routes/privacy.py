"""Personal data: a copy of everything kept about a person, and erasing former staff after a set time.

- Export: each person can download their own data (JSON); HR can download it for someone who asks.
- Retention: a company chooses how many years after leaving a former employee's identity is erased. A daily job
  does it, and an HR admin can do it at once for one person. Payroll amounts stay (they belong to the company's
  accounts) but no longer point to anyone: name, contacts, identity numbers, bank details, documents, opinions
  about the person (reviews, goals, 360 feedback) and free text are removed.
- Who looked: reading someone's documents, contracts, pay history or this export is written to the access log.
"""

import json
import uuid
from datetime import date, datetime, time
from decimal import Decimal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import LargeBinary, delete, func, inspect, or_, select, update
from sqlalchemy.orm import Session

from ..audit import PAY_ENTITIES, viewed
from ..auth import Person, current_person, manager
from ..models import (
    AccessLog,
    Applicant,
    Attendance,
    Base,
    BenefitEnrollment,
    Business,
    ChangeLog,
    Contract,
    Document,
    EmailLog,
    Employee,
    EmployeeCharge,
    FeedbackGiver,
    FeedbackRequest,
    Goal,
    GoalComment,
    LeaveRequest,
    Overtime,
    PayChange,
    Payslip,
    Review,
    Signature,
    utcnow,
)
from .api import my_employee, problem, tenant_db, today

router = APIRouter(prefix="/api")

PAY_MODELS = {Contract, Payslip, PayChange, EmployeeCharge, Overtime, BenefitEnrollment}
# Kept elsewhere in the export, or not about the person themselves.
NOT_LISTED = {Employee, AccessLog, ChangeLog, FeedbackGiver, Applicant, EmailLog}
NOT_SHOWN = {"org_id", "pending_payment_by_id", "requested_by_id"}


def _plain(value):
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    return value


def _row(obj) -> dict:
    out = {}
    for attr in inspect(obj).mapper.column_attrs:
        column = attr.columns[0]
        if attr.key in NOT_SHOWN or isinstance(column.type, LargeBinary):
            continue
        out[attr.key] = _plain(getattr(obj, attr.key))
    return out


def _models_about_people():
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if "employee_id" in mapper.columns and cls not in NOT_LISTED:
            yield cls


def export(db: Session, e: Employee, with_pay: bool, as_subject: bool) -> dict:
    """Everything kept about this person. as_subject: the person asked for their own copy (feedback about them is
    included only when it was shared with them, and anonymous givers stay anonymous either way)."""
    record = _row(e)
    record["code"] = e.code
    record["department"] = e.department.name if e.department else None
    record["manager"] = e.manager.full_name if e.manager else None
    out: dict = {"exported_at": utcnow().isoformat(), "company": db.get(Business, e.org_id).name, "person": record}
    for cls in sorted(_models_about_people(), key=lambda c: c.__tablename__):
        if cls in PAY_MODELS and not with_pay:
            continue
        rows = db.scalars(select(cls).where(cls.org_id == e.org_id, cls.employee_id == e.id)).all()
        if rows:
            out[cls.__tablename__] = [_row(r) for r in rows]
    goals = out.get("goals", [])
    for g in goals:
        g["comments"] = [_row(c) for c in db.scalars(select(GoalComment).where(GoalComment.goal_id == uuid.UUID(g["id"]))
                                                     .order_by(GoalComment.created_at))]
    about = []
    for r in db.scalars(select(FeedbackRequest).where(FeedbackRequest.org_id == e.org_id, FeedbackRequest.subject_id == e.id)):
        if as_subject and not (r.share_with_subject and r.status == "closed"):
            continue
        item = {"questions": r.questions, "status": r.status, "created_at": r.created_at.isoformat(), "answers": []}
        for g in r.givers:
            if g.status != "done":
                continue
            answer = {"relation": g.relation, "answers": g.answers, "rating": g.rating}
            if not r.anonymous or g.relation == "self":
                answer["by"] = g.employee.full_name
            item["answers"].append(answer)
        about.append(item)
    if about:
        out["feedback_about_me"] = about
    given = db.scalars(select(FeedbackGiver).where(FeedbackGiver.org_id == e.org_id, FeedbackGiver.employee_id == e.id,
                                                   FeedbackGiver.status == "done")).all()
    if given:
        out["feedback_i_gave"] = [{"relation": g.relation, "answers": g.answers, "rating": g.rating,
                                   "submitted_at": _plain(g.submitted_at)} for g in given]
    changes = db.scalars(select(ChangeLog).where(ChangeLog.org_id == e.org_id, ChangeLog.employee_id == e.id)
                         .order_by(ChangeLog.created_at)).all()
    out["change_history"] = [{"when": c.created_at.isoformat(), "what": c.entity, "action": c.action, "by": c.user_name,
                              "changes": c.changes} for c in changes if with_pay or c.entity not in PAY_ENTITIES]
    out["who_looked"] = [{"when": a.created_at.isoformat(), "what": a.what, "by": a.user_name}
                         for a in db.scalars(select(AccessLog).where(AccessLog.org_id == e.org_id, AccessLog.employee_id == e.id)
                                             .order_by(AccessLog.created_at))]
    return out


def _download(data: dict, e: Employee) -> Response:
    body = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    return Response(body, media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="personal-data-{e.code}.json"', "Cache-Control": "private, no-store"})


@router.get("/me/personal-data.json")
def my_data(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = my_employee(db, person)
    if e is None:
        raise problem(404, "not_found")
    return _download(export(db, e, with_pay=True, as_subject=True), e)


@router.get("/employees/{employee_id}/personal-data.json")
def person_data(employee_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if not person.can("people"):
        raise problem(403, "no_people_access")
    e = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.org_id == person.org_id))
    if e is None:
        raise problem(404, "not_found")
    viewed(db, person, e.id, "export")
    return _download(export(db, e, with_pay=person.can("read_pay"), as_subject=False), e)


# ---------- retention and erasing ----------

class PrivacyIn(BaseModel):
    retention_years: int | None = Field(default=None, ge=1, le=50)


@router.get("/settings/privacy")
def get_privacy(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    return {"retention_years": b.retention_years, "due": len(due(db, b, today()))}


@router.put("/settings/privacy")
def set_privacy(data: PrivacyIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    b.retention_years = data.retention_years
    db.commit()
    return {"retention_years": b.retention_years, "due": len(due(db, b, today()))}


def due(db: Session, b: Business, day: date) -> list[Employee]:
    """Former staff whose time is up: left at least retention_years ago and not erased yet."""
    if not b.retention_years:
        return []
    try:
        cutoff = day.replace(year=day.year - b.retention_years)
    except ValueError:  # 29 February
        cutoff = day.replace(year=day.year - b.retention_years, day=28)
    return list(db.scalars(select(Employee).where(Employee.org_id == b.id, Employee.status == "left",
                                                  Employee.anonymised_at.is_(None), Employee.left_on <= cutoff)))


ERASED = "•"


def erase(db: Session, e: Employee) -> None:
    """Remove who this former employee was. Amounts on payslips, contracts and charges stay for the accounts."""
    old_name, old_email = e.full_name, (e.email or "").lower()
    alias_first, alias_last = "Former employee", e.code
    alias = f"{alias_first} {alias_last}"
    for field in ("gender", "date_of_birth", "national_id", "rssb_number", "tin", "phone", "email", "address", "emergency_name",
                  "emergency_phone", "bank_name", "bank_account", "momo_number", "note", "left_reason", "pending_payment",
                  "pending_payment_by", "pending_payment_by_id", "pending_payment_at", "w4_filing_status"):
        setattr(e, field, None)
    e.first_name, e.last_name = alias_first, alias_last
    e.custom_fields = {}
    e.photo, e.photo_at = None, None
    e.w4_step2, e.w4_credits, e.w4_other_income, e.w4_deductions, e.w4_extra = False, 0, 0, 0, 0
    e.anonymised_at = utcnow()
    org, eid = e.org_id, e.id
    db.execute(update(Payslip).where(Payslip.org_id == org, Payslip.employee_id == eid).values(employee_name=alias))
    db.execute(update(LeaveRequest).where(LeaveRequest.org_id == org, LeaveRequest.employee_id == eid)
               .values(reason=None, decision_note=None))
    db.execute(update(LeaveRequest).where(LeaveRequest.org_id == org, LeaveRequest.employee_id == eid,
                                          LeaveRequest.requested_by_name == old_name).values(requested_by_name=alias))
    db.execute(update(Attendance).where(Attendance.org_id == org, Attendance.employee_id == eid).values(note=None))
    db.execute(update(Signature).where(Signature.org_id == org, Signature.employee_id == eid)
               .values(signed_name=alias, ip=None, user_agent=None, decline_reason=None))
    db.execute(update(Applicant).where(Applicant.org_id == org, Applicant.employee_id == eid)
               .values(first_name=alias_first, last_name=alias_last, email=ERASED, phone=None, message=None,
                       cv_filename=None, cv_content_type=None, cv_data=None))
    if old_email:
        db.execute(update(EmailLog).where(EmailLog.org_id == org, func.lower(EmailLog.to) == old_email).values(to=ERASED))
    db.execute(delete(Document).where(Document.org_id == org, Document.employee_id == eid))
    db.execute(delete(Review).where(Review.org_id == org, Review.employee_id == eid))
    db.execute(delete(Goal).where(Goal.org_id == org, Goal.employee_id == eid))
    db.execute(delete(FeedbackRequest).where(FeedbackRequest.org_id == org, FeedbackRequest.subject_id == eid))
    db.flush()  # writes the change history row for the record, which still holds the old values
    for c in db.scalars(select(ChangeLog).where(ChangeLog.org_id == org, or_(ChangeLog.employee_id == eid,
                                                                              ChangeLog.entity_id == str(eid)))):
        c.label = alias
        if c.entity == "employee":
            c.changes = {k: [ERASED, ERASED] for k in c.changes}
    actor = db.info.get("actor") or ("Nezal HR", None)
    db.add(ChangeLog(org_id=org, entity="employee", entity_id=str(eid), employee_id=eid, action="erased", changes={},
                     label=alias, user_name=actor[0][:120], user_email=actor[1]))


class EraseIn(BaseModel):
    confirm: str = Field(min_length=1, max_length=20)  # the employee code, typed again


@router.post("/employees/{employee_id}/erase")
def erase_now(employee_id: uuid.UUID, data: EraseIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if (person.hr_role or person.base_role) != "admin":
        raise problem(403, "admins_only")
    e = db.scalar(select(Employee).where(Employee.id == employee_id, Employee.org_id == person.org_id))
    if e is None:
        raise problem(404, "not_found")
    if e.status != "left":
        raise problem(409, "still_employed")
    if e.anonymised_at is not None:
        raise problem(409, "already_erased")
    if data.confirm.strip().upper() != e.code:
        raise problem(422, "confirm_code", "confirm")
    erase(db, e)
    db.commit()
    return {"id": str(e.id), "name": e.full_name, "anonymised_at": e.anonymised_at.isoformat()}


def run_retention(day: date | None = None) -> dict[str, int]:
    """For every company: erase former staff whose time is up. Safe to run often."""
    from .. import reminders
    from ..db import tenant_session

    day = day or today()
    done = {}
    for org in reminders.business_ids():
        with tenant_session(org) as db:
            db.info["actor"] = ("Nezal HR (retention)", None)
            b = db.get(Business, org)
            if b is None:
                continue
            people = due(db, b, day)
            for e in people:
                erase(db, e)
            db.commit()
            if people:
                done[str(org)] = len(people)
    return done

