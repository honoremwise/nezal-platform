"""Hiring: job openings, applicants and the public careers page.

- Owners, administrators and HR managers write openings and move applicants through the
  stages: new, screening, interview, offer, then hired or rejected. Each move is noted.
- Open jobs appear at hr.<business>.<domain>/careers, where anyone can apply with a CV
  (PDF or Word, 5 MB at most). One application per email per job.
- Hiring an applicant creates their employee record (and can start a joining checklist).
"""

import base64
import binascii
import html
import re
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import richtext
from ..auth import Person, business_slug, manager
from ..db import tenant_session
from ..models import Applicant, ApplicantNote, Business, Employee, Job
from .api import clean, get_department, problem, tenant_db, today, who
from .people import _file_type, _safe_name

router = APIRouter(prefix="/api")
MAX_CV = 5_000_000


# ---------- openings ----------

class JobIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    department_id: uuid.UUID | None = None
    location: str | None = Field(default=None, max_length=120)
    kind: Literal["permanent", "fixed_term", "casual", "internship"] = "permanent"
    description: str = Field(min_length=1, max_length=6_000_000)  # formatted text (pictures inside), cleaned
    openings: int = Field(default=1, ge=1, le=500)
    closes_on: date | None = None
    status: Literal["draft", "open", "closed"] = "draft"

    @field_validator("title")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v

    @field_validator("description")
    @classmethod
    def _formatted(cls, v: str) -> str:
        v = richtext.clean(v)
        if richtext.is_empty(v) or len(richtext.plain(v)) > 8000:
            raise ValueError("required" if richtext.is_empty(v) else "too long")
        return v


def job_out(j: Job, counts: dict | None = None) -> dict:
    return {"id": str(j.id), "title": j.title, "department_id": str(j.department_id) if j.department_id else None,
            "department": j.department.name if j.department else None, "location": j.location, "kind": j.kind,
            "description": richtext.show(j.description), "openings": j.openings,
            "closes_on": j.closes_on.isoformat() if j.closes_on else None, "status": j.status,
            "created_at": j.created_at.isoformat(), "applicants": counts or {}}


def _job(db: Session, person: Person, job_id: uuid.UUID) -> Job:
    j = db.scalar(select(Job).where(Job.id == job_id, Job.org_id == person.org_id))
    if j is None:
        raise problem(404, "not_found", "job_id")
    return j


@router.get("/jobs")
def list_jobs(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    counts: dict = {}
    for job_id, stage, n in db.execute(select(Applicant.job_id, Applicant.stage, func.count())
                                       .where(Applicant.org_id == person.org_id).group_by(Applicant.job_id, Applicant.stage)):
        counts.setdefault(job_id, {})[stage] = n
    rows = db.scalars(select(Job).where(Job.org_id == person.org_id).order_by(Job.status != "open", Job.created_at.desc()))
    return [job_out(j, counts.get(j.id)) for j in rows]


@router.post("/jobs", status_code=201)
def create_job(data: JobIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if data.department_id is not None:
        get_department(db, person, data.department_id)
    j = Job(org_id=person.org_id, title=data.title, department_id=data.department_id, location=clean(data.location),
            kind=data.kind, description=data.description, openings=data.openings, closes_on=data.closes_on,
            status=data.status, user_name=who(person))
    db.add(j)
    db.commit()
    db.refresh(j)
    return job_out(j)


@router.put("/jobs/{job_id}")
def update_job(job_id: uuid.UUID, data: JobIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    j = _job(db, person, job_id)
    if data.department_id is not None:
        get_department(db, person, data.department_id)
    j.title, j.department_id, j.location, j.kind = data.title, data.department_id, clean(data.location), data.kind
    j.description, j.openings, j.closes_on, j.status = data.description, data.openings, data.closes_on, data.status
    db.commit()
    db.refresh(j)
    return job_out(j)


# ---------- applicants ----------

def applicant_out(a: Applicant, notes: list | None = None) -> dict:
    data = {"id": str(a.id), "job_id": str(a.job_id), "job": a.job.title, "first_name": a.first_name,
            "last_name": a.last_name, "name": a.full_name, "email": a.email, "phone": a.phone, "message": a.message,
            "source": a.source, "stage": a.stage, "rating": a.rating, "has_cv": a.cv_filename is not None,
            "cv_filename": a.cv_filename, "employee_id": str(a.employee_id) if a.employee_id else None,
            "created_at": a.created_at.isoformat()}
    if notes is not None:
        data["notes"] = [{"text": n.text, "user_name": n.user_name, "created_at": n.created_at.isoformat()} for n in notes]
    return data


def _applicant(db: Session, person: Person, applicant_id: uuid.UUID) -> Applicant:
    a = db.scalar(select(Applicant).where(Applicant.id == applicant_id, Applicant.org_id == person.org_id))
    if a is None:
        raise problem(404, "not_found")
    return a


@router.get("/jobs/{job_id}/applicants")
def list_applicants(job_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    j = _job(db, person, job_id)
    rows = db.scalars(select(Applicant).where(Applicant.job_id == j.id).order_by(Applicant.created_at.desc()))
    return [applicant_out(a) for a in rows]


@router.get("/applicants/{applicant_id}")
def get_applicant(applicant_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = _applicant(db, person, applicant_id)
    notes = db.scalars(select(ApplicantNote).where(ApplicantNote.applicant_id == a.id).order_by(ApplicantNote.created_at))
    return applicant_out(a, list(notes))


class ApplicantIn(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=32)
    message: str | None = Field(default=None, max_length=3000)
    cv_filename: str | None = Field(default=None, max_length=200)
    cv_base64: str | None = Field(default=None, max_length=7_000_000)

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _new_applicant(db: Session, org_id: uuid.UUID, job: Job, data: ApplicantIn, source: str) -> Applicant:
    email = str(data.email).lower()
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"apply:{job.id}:{email}"})
    if db.scalar(select(Applicant.id).where(Applicant.job_id == job.id, Applicant.email == email)) is not None:
        raise problem(409, "already_applied", "email")
    a = Applicant(org_id=org_id, job_id=job.id, first_name=data.first_name, last_name=data.last_name, email=email,
                  phone=clean(data.phone), message=clean(data.message), source=source, stage="new", rating=0)
    if data.cv_base64:
        try:
            raw = base64.b64decode(data.cv_base64, validate=True)
        except (binascii.Error, ValueError):
            raise problem(422, "file_type", "cv")
        if len(raw) > MAX_CV:
            raise problem(413, "file_too_big", "cv")
        content_type, ext = _file_type(raw, data.cv_filename or "cv")
        if not content_type.startswith(("application/pdf", "application/vnd.openxml")):
            raise problem(415, "file_type", "cv")
        a.cv_filename, a.cv_content_type, a.cv_data = _safe_name(data.cv_filename or "cv", ext), content_type, raw
    db.add(a)
    return a


@router.post("/jobs/{job_id}/applicants", status_code=201)
def add_applicant(job_id: uuid.UUID, data: ApplicantIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    j = _job(db, person, job_id)
    a = _new_applicant(db, person.org_id, j, data, "manual")
    db.flush()
    db.add(ApplicantNote(org_id=person.org_id, applicant_id=a.id, text="Added by hand", user_name=who(person)))
    db.commit()
    return applicant_out(a)


class MoveIn(BaseModel):
    stage: Literal["new", "screening", "interview", "offer", "rejected"] | None = None
    rating: int | None = Field(default=None, ge=0, le=5)
    note: str | None = Field(default=None, max_length=2000)


@router.post("/applicants/{applicant_id}")
def update_applicant(applicant_id: uuid.UUID, data: MoveIn, person: Person = Depends(manager),
                     db: Session = Depends(tenant_db)):
    """Move to a stage, rate, or write a note (hiring has its own action)."""
    a = _applicant(db, person, applicant_id)
    if a.stage == "hired" and data.stage is not None:
        raise problem(409, "already_hired")
    if data.stage is not None and data.stage != a.stage:
        db.add(ApplicantNote(org_id=person.org_id, applicant_id=a.id, text=f"Stage: {a.stage} → {data.stage}",
                             user_name=who(person)))
        a.stage = data.stage
    if data.rating is not None:
        a.rating = data.rating
    if clean(data.note):
        db.add(ApplicantNote(org_id=person.org_id, applicant_id=a.id, text=clean(data.note), user_name=who(person)))
    db.commit()
    return get_applicant(applicant_id, person, db)


@router.get("/applicants/{applicant_id}/cv")
def download_cv(applicant_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = _applicant(db, person, applicant_id)
    if a.cv_data is None:
        raise problem(404, "not_found")
    return Response(a.cv_data, media_type=a.cv_content_type, headers={
        "Content-Disposition": f'attachment; filename="{a.cv_filename}"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


class HireIn(BaseModel):
    hire_date: date
    job_title: str | None = Field(default=None, max_length=80)
    checklist_id: uuid.UUID | None = None


@router.post("/applicants/{applicant_id}/hire")
def hire_applicant(applicant_id: uuid.UUID, data: HireIn, person: Person = Depends(manager),
                   db: Session = Depends(tenant_db)):
    from .employees import EmployeeIn, create_employee
    from .people import StartIn, start_checklist

    a = _applicant(db, person, applicant_id)
    if a.stage == "hired":
        raise problem(409, "already_hired")
    employee = create_employee(EmployeeIn(first_name=a.first_name, last_name=a.last_name, email=a.email, phone=a.phone,
                                          department_id=a.job.department_id, job_title=data.job_title or a.job.title,
                                          hire_date=data.hire_date), person, db)
    a = _applicant(db, person, applicant_id)
    a.stage, a.employee_id = "hired", uuid.UUID(employee["id"])
    db.add(ApplicantNote(org_id=person.org_id, applicant_id=a.id, text=f"Hired, starting {data.hire_date.isoformat()}",
                         user_name=who(person)))
    db.commit()
    if data.checklist_id is not None:
        start_checklist(uuid.UUID(employee["id"]), StartIn(checklist_id=data.checklist_id), person, db)
    return {"employee_id": employee["id"], "applicant": get_applicant(applicant_id, person, db)}


# ---------- the public careers page (no sign-in) ----------

def _public_business(request: Request) -> uuid.UUID:
    slug = business_slug(request)
    if slug is None:
        raise problem(404, "not_found")
    with tenant_session("") as db:
        org_id = db.scalar(text("SELECT business_id_for_slug(:s)"), {"s": slug})
    if org_id is None:
        raise problem(404, "not_found")
    return org_id


def _public_job(j: Job) -> dict:
    return {"id": str(j.id), "title": j.title, "department": j.department.name if j.department else None,
            "location": j.location, "kind": j.kind, "description": richtext.show(j.description),
            "closes_on": j.closes_on.isoformat() if j.closes_on else None}


def _open(query, on: date):
    return query.where(Job.status == "open", (Job.closes_on.is_(None)) | (Job.closes_on >= on))


@router.get("/public/jobs")
def public_jobs(request: Request):
    org_id = _public_business(request)
    with tenant_session(org_id) as db:
        business = db.get(Business, org_id)
        rows = db.scalars(_open(select(Job).where(Job.org_id == org_id), today()).order_by(Job.created_at.desc())).all()
        return {"business": business.name, "jobs": [_public_job(j) for j in rows]}


def _open_job(request: Request, job_id: str) -> tuple[Job | None, str]:
    """An open job of the business at this address, and the business name."""
    org_id = _public_business(request)
    try:
        wanted = uuid.UUID(job_id)
    except ValueError:
        wanted = None
    with tenant_session(org_id) as db:
        business = db.get(Business, org_id)
        job = db.scalar(_open(select(Job).where(Job.org_id == org_id, Job.id == wanted), today())) if wanted else None
        if job is not None:
            db.expunge(job)
        return job, business.name


def _origin(request: Request) -> str:
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    return f"{scheme}://{request.headers.get('host', request.url.netloc)}"


PICTURE = re.compile(r'<img[^>]*\bsrc="data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=]+)"')


@router.get("/public/jobs/{job_id}/share", response_class=HTMLResponse)
def share_page(request: Request, job_id: str):
    """The link people share: WhatsApp, LinkedIn, Facebook, X and Telegram read its preview (title, company,
    summary, first picture); a person is sent straight on to the job on the careers page."""
    job, business = _open_job(request, job_id)
    origin = _origin(request)
    if job is None:
        return RedirectResponse(f"{origin}/careers", status_code=302)
    target = f"{origin}/careers#job-{job.id}"
    words = " ".join(richtext.plain(richtext.show(job.description)).split())
    summary = words[:200] + ("…" if len(words) > 200 else "")
    title = f"{job.title} – {business}"
    e = lambda v: html.escape(v, quote=True)  # noqa: E731
    picture = (f'<meta property="og:image" content="{e(origin)}/api/public/jobs/{job.id}/picture">'
               '<meta name="twitter:card" content="summary_large_image">'
               if PICTURE.search(job.description or "") else '<meta name="twitter:card" content="summary">')
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{e(title)}</title>
<meta name="description" content="{e(summary)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{e(business)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(summary)}">
<meta property="og:url" content="{e(origin)}/api/public/jobs/{job.id}/share">
{picture}
<meta name="twitter:title" content="{e(title)}">
<meta name="twitter:description" content="{e(summary)}">
<meta http-equiv="refresh" content="0; url={e(target)}">
<link rel="canonical" href="{e(target)}">
</head><body><p><a href="{e(target)}">{e(title)}</a></p></body></html>"""
    return HTMLResponse(page, headers={"Cache-Control": "public, max-age=300"})


@router.get("/public/jobs/{job_id}/picture")
def share_picture(request: Request, job_id: str):
    """The first picture of an open job's advert, for link previews."""
    job, _ = _open_job(request, job_id)
    found = PICTURE.search(job.description or "") if job else None
    if found is None:
        raise problem(404, "not_found")
    try:
        data = base64.b64decode(found.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise problem(404, "not_found")
    return Response(data, media_type=f"image/{found.group(1)}", headers={"Cache-Control": "public, max-age=3600",
                                                                         "X-Content-Type-Options": "nosniff"})


class ApplyIn(ApplicantIn):
    website: str | None = Field(default=None, max_length=200)  # left empty by people; filled by spam robots


@router.post("/public/jobs/{job_id}/apply", status_code=201)
def apply(job_id: uuid.UUID, data: ApplyIn, request: Request):
    org_id = _public_business(request)
    if data.website:
        return {"ok": True}  # quietly dropped
    with tenant_session(org_id) as db:
        j = db.scalar(_open(select(Job).where(Job.id == job_id, Job.org_id == org_id), today()))
        if j is None:
            raise problem(404, "not_found")
        _new_applicant(db, org_id, j, data, "careers")
        db.commit()
    return {"ok": True}
