"""Without signing in, on campus.<university>.<domain>:

- /api/public/admissions: the university's open intakes, their programmes and the documents asked for;
- /api/public/files: an applicant uploads a document first and gets back an id and a claim;
- /api/public/applications: the application, with the documents' ids and claims; a private link comes back
  (and by email): /my-application/<token>;
- /api/public/applications/<token>: the applicant follows it, accepts or declines an offer, prints the letter.
"""

import secrets
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import admissions, fees, files
from ..auth import business_slug
from ..db import owner_engine, session_for
from ..models import SPONSORS, Application, ApplicationFile, Business, Intake, utcnow
from .api import clean, problem

router = APIRouter(prefix="/api/public")
UPLOADS_PER_HOUR = 300  # per university, from the public form
APPLICATIONS_PER_HOUR = 5  # from one email address


def business_of(request: Request) -> uuid.UUID:
    """The university this address belongs to (the table owner reads it: there is no signed-in person here)."""
    slug = business_slug(request)
    if slug is None:
        raise problem(404, "not_found")
    with owner_engine().connect() as conn:
        org_id = conn.execute(text("SELECT id FROM businesses WHERE slug = :s"), {"s": slug}).scalar()
    if org_id is None:
        raise problem(404, "not_found")
    return org_id


def public_db(request: Request) -> Iterator[Session]:
    yield from session_for(business_of(request))


def _business(db: Session) -> Business:
    b = db.scalar(select(Business))
    if b is None:
        raise problem(404, "not_found")
    return b


def intake_out(i: Intake) -> dict:
    return {"id": str(i.id), "name": i.name, "opens_on": i.opens_on.isoformat(), "closes_on": i.closes_on.isoformat(),
            "classes_start_on": i.classes_start_on.isoformat() if i.classes_start_on else None,
            "instructions": i.instructions, "requirements": i.requirements,
            "programmes": [admissions.programme_brief(p.programme) for p in i.programmes if p.programme.is_active]}


@router.get("/admissions")
def open_intakes(db: Session = Depends(public_db)):
    b = _business(db)
    today = admissions.today_of(b)
    intakes = db.scalars(select(Intake).where(Intake.is_published.is_(True), Intake.opens_on <= today, Intake.closes_on >= today)
                         .order_by(Intake.closes_on)).all()
    upcoming = db.scalars(select(Intake).where(Intake.is_published.is_(True), Intake.opens_on > today)
                          .order_by(Intake.opens_on).limit(3)).all()
    return {"university": b.name, "today": today.isoformat(), "intakes": [intake_out(i) for i in intakes],
            "upcoming": [{"name": i.name, "opens_on": i.opens_on.isoformat()} for i in upcoming]}


@router.post("/files", status_code=201)
async def upload(request: Request, db: Session = Depends(public_db)):
    """The document as the request body; its name in the X-File-Name header (URL-encoded)."""
    b = _business(db)
    if int(request.headers.get("content-length") or 0) > files.MAX_BYTES:
        raise problem(413, "file_too_big")
    recent = db.scalar(select(func.count()).select_from(ApplicationFile).where(
        ApplicationFile.created_at > utcnow() - timedelta(hours=1)))
    if recent >= UPLOADS_PER_HOUR:
        raise problem(429, "too_many_requests")
    data = await request.body()
    name, content_type = files.check(unquote(request.headers.get("x-file-name") or ""), data)
    f = ApplicationFile(org_id=b.id, claim=secrets.token_urlsafe(24), filename=name, content_type=content_type,
                        size=len(data), data=data)
    db.add(f)
    db.commit()
    return {"id": str(f.id), "claim": f.claim, "name": f.filename, "size": f.size}


class Upload(BaseModel):
    id: uuid.UUID
    claim: str = Field(max_length=43)
    requirement: str = Field(max_length=40)


class ApplyIn(BaseModel):
    intake_id: uuid.UUID
    first_name: str = Field(min_length=1, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    other_names: str | None = Field(default=None, max_length=80)
    gender: Literal["female", "male", "other"] | None = None
    date_of_birth: date
    national_id: str | None = Field(default=None, max_length=40)
    nationality: str = Field(min_length=1, max_length=60)
    email: EmailStr
    phone: str = Field(min_length=6, max_length=32)
    address: str | None = Field(default=None, max_length=300)
    guardian_name: str | None = Field(default=None, max_length=120)
    guardian_phone: str | None = Field(default=None, max_length=32)
    previous_school: str | None = Field(default=None, max_length=160)
    qualification: str | None = Field(default=None, max_length=160)
    results: str | None = Field(default=None, max_length=3000)
    sponsor: Literal[SPONSORS] = "self"  # type: ignore[valid-type]
    first_choice_id: uuid.UUID
    second_choice_id: uuid.UUID | None = None
    documents: list[Upload] = Field(default_factory=list, max_length=20)
    locale: Literal["en", "rw", "fr", "sw"] = "en"
    website: str = ""  # left empty by people; robots fill in every field

    @field_validator("date_of_birth")
    @classmethod
    def plausible_birth(cls, v: date) -> date:
        if not (date(1900, 1, 1) <= v <= date.today() - timedelta(days=365 * 12)):
            raise ValueError("date_of_birth")
        return v


@router.post("/applications", status_code=201)
def apply(data: ApplyIn, db: Session = Depends(public_db)):
    b = _business(db)
    if data.website:
        return {"number": "", "token": ""}  # a robot: pretend it worked
    intake = db.get(Intake, data.intake_id)
    if intake is None or not admissions.is_open(intake, admissions.today_of(b)):
        raise problem(409, "intake_closed", "intake_id")
    for field, pid in (("first_choice_id", data.first_choice_id), ("second_choice_id", data.second_choice_id)):
        if pid is not None:
            o = admissions.offer(intake, pid)
            if o is None or not o.programme.is_active:
                raise problem(422, "programme_not_offered", field)
    if data.second_choice_id == data.first_choice_id:
        raise problem(422, "same_choice", "second_choice_id")
    email = str(data.email).lower()
    if db.scalar(select(Application.id).where(Application.intake_id == intake.id, Application.email == email,
                                              Application.status != "withdrawn")):
        raise problem(409, "already_applied", "email")
    recent = db.scalar(select(func.count()).select_from(Application).where(
        Application.email == email, Application.created_at > utcnow() - timedelta(hours=1)))
    if recent >= APPLICATIONS_PER_HOUR:
        raise problem(429, "too_many_requests")
    keys = {r["key"] for r in intake.requirements}
    docs = []
    for i, d in enumerate(data.documents):
        f = db.get(ApplicationFile, d.id)
        if (f is None or f.application_id is not None or f.claim != d.claim or d.requirement not in keys
                or f.created_at < utcnow() - timedelta(hours=24)):
            raise problem(422, "file_unknown", f"documents.{i}")
        docs.append((f, d.requirement))
    sent = {r for _, r in docs}
    for r in intake.requirements:
        if r.get("required") and r["key"] not in sent:
            raise problem(422, "document_missing", f"documents.{r['key']}")
    a = Application(
        org_id=b.id, intake=intake, number=admissions.new_number(b, intake), token=admissions.new_token(),
        first_name=clean(data.first_name), last_name=clean(data.last_name), other_names=clean(data.other_names),
        gender=data.gender, date_of_birth=data.date_of_birth, national_id=clean(data.national_id),
        nationality=clean(data.nationality), email=email, phone=clean(data.phone), address=clean(data.address),
        guardian_name=clean(data.guardian_name), guardian_phone=clean(data.guardian_phone),
        previous_school=clean(data.previous_school), qualification=clean(data.qualification),
        results=(data.results or "").strip() or None, sponsor=data.sponsor, locale=data.locale,
        first_choice_id=data.first_choice_id, second_choice_id=data.second_choice_id, status="submitted",
        fee=intake.application_fee, fee_status="unpaid" if intake.application_fee else None)
    db.add(a)
    db.flush()
    for f, requirement in docs:
        f.application_id, f.requirement = a.id, requirement
    db.refresh(a)
    admissions.tell(db, a, "received")
    db.commit()
    return {"number": a.number, "token": a.token}


# ---------- the applicant's private link ----------

def _by_token(db: Session, token: str) -> Application:
    a = db.scalar(select(Application).where(Application.token == token)) if 30 <= len(token) <= 43 else None
    if a is None:
        raise problem(404, "not_found")
    return a


def mine_out(db: Session, a: Application) -> dict:
    b = db.get(Business, a.org_id)
    decided = a.status in ("admitted", "waitlisted", "rejected", "accepted", "declined", "enrolled")
    return {"university": b.name, "number": a.number, "status": a.status, "name": a.full_name, "email": a.email,
            "intake": a.intake.name, "submitted_at": a.created_at.isoformat(),
            "first_choice": admissions.programme_brief(a.first_choice),
            "second_choice": admissions.programme_brief(a.second_choice),
            "admitted_programme": admissions.programme_brief(a.admitted_programme) if decided else None,
            "decision_note": a.decision_note if decided else None,
            "documents": [{"name": f["name"], "requirement": f["requirement"]} for f in admissions.files_of(db, a.id)],
            "requirements": a.intake.requirements, "letter": admissions.letter(db, a), "locale": a.locale,
            "fee": {"amount": fees.text(a.fee), "currency": b.currency, "status": a.fee_status, "reference": a.fee_reference,
                    "paid_on": a.fee_paid_on.isoformat() if a.fee_paid_on else None,
                    "how_to_pay": b.payment_instructions} if a.fee else None}


@router.get("/applications/{token}")
def my_application(token: str, db: Session = Depends(public_db)):
    return mine_out(db, _by_token(db, token))


class FeePaidIn(BaseModel):
    reference: str = Field(min_length=3, max_length=80)
    paid_on: date


@router.post("/applications/{token}/fee")
def report_fee(token: str, data: FeePaidIn, db: Session = Depends(public_db)):
    """The applicant gives the bank or Mobile Money reference of their application fee; the office checks it."""
    a = _by_token(db, token)
    if a.fee is None:
        raise problem(409, "no_application_fee")
    if a.fee_status in ("paid", "waived"):
        raise problem(409, "fee_settled")
    if data.paid_on > admissions.today_of(db.get(Business, a.org_id)):
        raise problem(422, "in_future", "paid_on")
    a.fee_status, a.fee_reference, a.fee_paid_on = "reported", data.reference.strip(), data.paid_on
    db.commit()
    return mine_out(db, a)


class RespondIn(BaseModel):
    answer: Literal["accept", "decline", "withdraw"]


@router.post("/applications/{token}/respond")
def respond(token: str, data: RespondIn, db: Session = Depends(public_db)):
    """Accept or decline an offered place; withdraw an application not decided yet."""
    a = _by_token(db, token)
    if data.answer == "withdraw":
        if a.status not in ("submitted", "review", "waitlisted"):
            raise problem(409, "cannot_withdraw")
        a.status = "withdrawn"
    else:
        if a.status != "admitted":
            raise problem(409, "no_offer")
        a.status = "accepted" if data.answer == "accept" else "declined"
    a.responded_at = utcnow()
    db.commit()
    return mine_out(db, a)

