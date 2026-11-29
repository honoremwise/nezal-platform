"""/api/academic: the end of the year (the registrar's office).

- Settings: the university's rules for moving up a year (share of the year's credits to pass, lowest year GPA),
  whether passed resits are capped at the lowest passing grade, whether students' own registrations wait for the
  head of department, and the fee for an official transcript.
- Moving up a year: for an academic year, each active student with published results gets a proposal (move up,
  repeat the year, or complete: final year passed); the registrar's office changes what it wants and applies it.
  Each decision is kept; deciding again for the same year first undoes the earlier one.
- Graduation: final-year students who earned the credits their programme needs and have no module left to pass;
  the registrar's office confirms who graduates, on a named list (e.g. "Graduation 2027").
- Transcript requests from the student portal: issued (an official transcript, the student is emailed) or declined
  (with a reason; a fee charged for it is waived).
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import fees, notify, results
from ..auth import Person, manager
from ..models import (AcademicYear, Adjustment, Business, Graduation, Programme, Progression, Student, Transcript,
                      TranscriptRequest, utcnow)
from .api import clean, problem, tenant_db, who
from .marks import issue_transcript, transcript_out

router = APIRouter(prefix="/api/academic")


def _get(db: Session, person: Person, model, item_id: uuid.UUID):
    item = db.get(model, item_id)
    if item is None or item.org_id != person.org_id:
        raise problem(404, "not_found")
    return item


# ---------- settings ----------

class SettingsIn(BaseModel):
    progression_percent: int = Field(default=100, ge=0, le=100)
    progression_min_gpa: Decimal | None = Field(default=None, ge=0, le=10)
    resit_cap: bool = True
    registration_approval: bool = False
    transcript_fee: str | None = Field(default=None, max_length=20)
    min_attendance: int | None = Field(default=None, ge=1, le=100)
    max_resits: int = Field(default=1, ge=0, le=5)


def settings_out(b: Business) -> dict:
    return {"progression_percent": b.progression_percent,
            "progression_min_gpa": f"{b.progression_min_gpa}" if b.progression_min_gpa is not None else None,
            "resit_cap": b.resit_cap, "registration_approval": b.registration_approval,
            "transcript_fee": fees.text(b.transcript_fee) if b.transcript_fee else None, "currency": b.currency,
            "min_attendance": b.min_attendance, "max_resits": b.max_resits}


@router.get("/settings")
def get_academic_settings(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return settings_out(db.get(Business, person.org_id))


@router.put("/settings")
def save_academic_settings(data: SettingsIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    fee = None
    if data.transcript_fee and data.transcript_fee.strip() not in ("", "0"):
        try:
            fee = fees.money(data.transcript_fee)
        except fees.Invalid as exc:
            raise problem(422, str(exc), "transcript_fee") from None
    b.progression_percent, b.resit_cap, b.registration_approval, b.transcript_fee = (
        data.progression_percent, data.resit_cap, data.registration_approval, fee)
    b.min_attendance, b.max_resits = data.min_attendance, data.max_resits
    b.progression_min_gpa = data.progression_min_gpa.quantize(Decimal("0.01")) if data.progression_min_gpa is not None else None
    db.commit()
    return settings_out(b)


# ---------- moving up a year ----------

def propose(b: Business, student: Student, year: dict) -> str | None:
    if not year["credits_attempted"]:
        return None
    share_ok = year["credits_earned"] * 100 >= year["credits_attempted"] * b.progression_percent
    gpa_ok = b.progression_min_gpa is None or (year["gpa"] is not None and year["gpa"] >= b.progression_min_gpa)
    if not (share_ok and gpa_ok):
        return "repeat"
    return "complete" if student.study_year >= student.programme.duration_years else "progress"


@router.get("/progression/{year_id}")
def progression(year_id: uuid.UUID, programme_id: uuid.UUID | None = None, person: Person = Depends(manager),
                db: Session = Depends(tenant_db)):
    y = _get(db, person, AcademicYear, year_id)
    b = db.get(Business, person.org_id)
    decided = {p.student_id: p for p in db.scalars(select(Progression).where(Progression.year_id == y.id))}
    query = select(Student).where(Student.status == "active")
    if programme_id:
        query = query.where(Student.programme_id == programme_id)
    rows = []
    for s in db.scalars(query.order_by(Student.programme_id, Student.study_year, Student.last_name)):
        year = results.year_summary(results.student_results(db, s), y.id)
        done = decided.get(s.id)
        if not year["credits_attempted"] and done is None:
            continue
        rows.append({"student_id": str(s.id), "reg_number": s.reg_number, "name": s.full_name, "programme": s.programme.code,
                     "study_year": s.study_year, "duration": s.programme.duration_years,
                     "credits_attempted": year["credits_attempted"], "credits_earned": year["credits_earned"],
                     "gpa": f"{year['gpa']}" if year["gpa"] is not None else None, "failed": year["failed"],
                     "proposed": propose(b, s, year),
                     "decided": {"decision": done.decision, "from_year": done.from_year, "to_year": done.to_year,
                                 "by": done.user_name} if done else None})
    return {"year": {"id": str(y.id), "name": y.name}, "rule": settings_out(b), "students": rows}


class Decision(BaseModel):
    student_id: uuid.UUID
    decision: Literal["progress", "repeat", "complete"]


class DecideIn(BaseModel):
    decisions: list[Decision] = Field(min_length=1, max_length=5000)


@router.post("/progression/{year_id}")
def decide(year_id: uuid.UUID, data: DecideIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Apply the decisions: moving up adds one to the year of study (never past the programme's length)."""
    y = _get(db, person, AcademicYear, year_id)
    counts = {"progress": 0, "repeat": 0, "complete": 0}
    for d in data.decisions:
        s = _get(db, person, Student, d.student_id)
        old = db.scalar(select(Progression).where(Progression.student_id == s.id, Progression.year_id == y.id))
        if old is not None:
            s.study_year = old.from_year  # undo the earlier decision first
        if d.decision == "progress" and s.study_year >= s.programme.duration_years:
            raise problem(422, "already_final_year", f"{s.reg_number}")
        year = results.year_summary(results.student_results(db, s), y.id)
        p = old or Progression(org_id=person.org_id, student_id=s.id, year_id=y.id)
        p.decision, p.from_year = d.decision, s.study_year
        p.to_year = s.study_year + 1 if d.decision == "progress" else s.study_year
        p.credits_attempted, p.credits_earned, p.gpa = year["credits_attempted"], year["credits_earned"], year["gpa"]
        p.user_name, p.created_at = who(person), utcnow()
        s.study_year, s.user_name = p.to_year, who(person)
        if old is None:
            db.add(p)
        counts[d.decision] += 1
    db.commit()
    return {"applied": counts}


# ---------- graduation ----------

def candidate(db: Session, s: Student) -> dict:
    res = results.student_results(db, s)
    left = results.outstanding(res)
    needed = s.programme.credits_required
    enough = res["credits_earned"] >= needed if needed else res["credits_attempted"] > 0
    final = s.study_year >= s.programme.duration_years
    reasons = [r for r, bad in (("not_final_year", not final), ("credits_short", not enough), ("modules_to_pass", bool(left))) if bad]
    return {"student_id": str(s.id), "reg_number": s.reg_number, "name": s.full_name, "programme": s.programme.code,
            "programme_name": s.programme.name, "credits_earned": res["credits_earned"], "credits_required": needed,
            "gpa": res["gpa"], "class": res["class"], "outstanding": left, "eligible": not reasons, "reasons": reasons}


@router.get("/graduation/candidates")
def candidates(programme_id: uuid.UUID | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Active students in the final year of their programme, and whether they can graduate."""
    query = select(Student).join(Programme, Programme.id == Student.programme_id).where(
        Student.status == "active", Student.study_year >= Programme.duration_years)
    if programme_id:
        query = query.where(Student.programme_id == programme_id)
    return {"students": [candidate(db, s) for s in db.scalars(query.order_by(Programme.code, Student.last_name))]}


class GraduateIn(BaseModel):
    list_name: str = Field(min_length=1, max_length=80)
    graduated_on: date
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=5000)


@router.post("/graduation")
def graduate(data: GraduateIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    done, refused = 0, []
    for sid in data.student_ids:
        s = _get(db, person, Student, sid)
        c = candidate(db, s)
        if s.status != "active" or not c["eligible"]:
            refused.append({"reg_number": s.reg_number, "reasons": c["reasons"] or ["not_active"]})
            continue
        db.add(Graduation(org_id=person.org_id, student_id=s.id, list_name=clean(data.list_name), graduated_on=data.graduated_on,
                          programme_id=s.programme_id, gpa=Decimal(c["gpa"]) if c["gpa"] else None, award_class=c["class"],
                          credits_earned=c["credits_earned"], user_name=who(person)))
        s.status, s.user_name = "graduated", who(person)
        done += 1
    db.commit()
    return {"graduated": done, "refused": refused}


@router.get("/graduation")
def graduates(list_name: str = "", format: str = "json", person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    lists = [{"name": n, "count": c, "graduated_on": d.isoformat()} for n, c, d in db.execute(
        select(Graduation.list_name, func.count(), func.max(Graduation.graduated_on)).group_by(Graduation.list_name)
        .order_by(func.max(Graduation.graduated_on).desc())).all()]
    chosen = list_name or (lists[0]["name"] if lists else "")
    rows = []
    for g in db.scalars(select(Graduation).where(Graduation.list_name == chosen)):
        p = db.get(Programme, g.programme_id)
        rows.append({"reg_number": g.student.reg_number, "name": g.student.full_name, "programme": p.code,
                     "programme_name": p.name, "level": p.level, "gpa": f"{g.gpa}" if g.gpa is not None else "",
                     "class": g.award_class or "", "credits": g.credits_earned, "graduated_on": g.graduated_on.isoformat()})
    rows.sort(key=lambda r: (r["programme"], r["name"]))
    if format == "csv":
        import csv
        import io
        buffer = io.StringIO()
        columns = ["reg_number", "name", "programme", "programme_name", "level", "gpa", "class", "credits", "graduated_on"]
        writer = csv.DictWriter(buffer, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
        return Response("﻿" + buffer.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="graduates.csv"'})
    return {"lists": lists, "list_name": chosen, "graduates": rows}


# ---------- transcript requests ----------

def request_out(r: TranscriptRequest) -> dict:
    return {"id": str(r.id), "student_id": str(r.student_id), "student": r.student.full_name, "reg_number": r.student.reg_number,
            "programme": r.student.programme.code, "purpose": r.purpose, "copies": r.copies, "status": r.status,
            "note": r.note, "fee": fees.text(r.fee) if r.fee else None, "transcript_id": str(r.transcript_id) if r.transcript_id else None,
            "handled_by": r.handled_by, "created_at": r.created_at.isoformat()}


@router.get("/transcript-requests")
def transcript_requests(status: str = "requested", person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    query = select(TranscriptRequest).order_by(TranscriptRequest.created_at)
    if status in ("requested", "issued", "declined"):
        query = query.where(TranscriptRequest.status == status)
    return [request_out(r) for r in db.scalars(query.limit(500))]


def _tell(db: Session, b: Business, r: TranscriptRequest, code: str | None = None) -> None:
    s = r.student
    if r.status == "issued":
        subject = f"{b.name}: your official transcript is ready"
        body = (f"Hello {s.first_name},\n\nYour official transcript is ready ({r.copies} cop{'y' if r.copies == 1 else 'ies'}). "
                f"Collect it at the registrar's office, or open it in the student portal: {notify.link(b.slug, '/student/results')}\n"
                f"Anyone can check it with the code {code} at {notify.link(b.slug, '/verify')}")
    else:
        subject = f"{b.name}: your transcript request"
        body = f"Hello {s.first_name},\n\nYour request for an official transcript was declined: {r.note}"
    notify.queue(db, b.id, s.email, subject, body, f"transcript_{r.status}", f"transcript:{r.id}:{r.status}")


@router.post("/transcript-requests/{request_id}/issue")
def issue_request(request_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = _get(db, person, TranscriptRequest, request_id)
    if r.status != "requested":
        raise problem(409, "request_handled")
    t = issue_transcript(r.student_id, person, db)  # commits; refuses when there are no published results
    r.status, r.transcript_id, r.handled_by, r.handled_at = "issued", uuid.UUID(t["id"]), who(person), utcnow()
    _tell(db, db.get(Business, person.org_id), r, t["code"])
    db.commit()
    return request_out(r)


class DeclineIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/transcript-requests/{request_id}/decline")
def decline_request(request_id: uuid.UUID, data: DeclineIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    r = _get(db, person, TranscriptRequest, request_id)
    if r.status != "requested":
        raise problem(409, "request_handled")
    r.status, r.note, r.handled_by, r.handled_at = "declined", clean(data.note), who(person), utcnow()
    b = db.get(Business, person.org_id)
    if r.fee:
        charged = db.scalar(select(Adjustment).where(Adjustment.student_id == r.student_id, Adjustment.kind == "charge",
                                                     Adjustment.reason == f"Official transcript ({str(r.id)[:8]})"))
        if charged is not None:
            db.add(Adjustment(org_id=b.id, student_id=r.student_id, year_id=charged.year_id, kind="waiver", amount=charged.amount,
                              reason=f"Transcript request declined ({str(r.id)[:8]})", user_name=who(person)))
    _tell(db, b, r)
    db.commit()
    return request_out(r)


_ = (Transcript, transcript_out)
