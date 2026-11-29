"""/internal/students: Nezal Campus gives each student their own Nezal account (server to server, with the
platform's internal key).

A student is a member of their university with the role "student": they open that university's Campus (their
student portal) and nothing else, they are not on the team page, and they are never counted in the university's
bill. Someone without a Nezal account is invited by email to set their password; someone who has one already
(for example a member of staff of another company) simply gets access with the same email and password.
"""

import uuid

from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import i18n, mailer
from ..config import get_settings
from ..db import get_db
from ..models import Invitation, Membership, Organization, User, utcnow
from ..services import invite
from .calendar import _app

router = APIRouter(prefix="/internal/students")


class StudentIn(BaseModel):
    org: uuid.UUID
    email: str = Field(min_length=3, max_length=254)
    full_name: str = Field(min_length=1, max_length=120)
    locale: str = "en"


def _org(db: Session, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail={"code": "not_found"})
    return org


def _address(email: str) -> str:
    try:
        return validate_email(email, check_deliverability=False).normalized.lower()
    except EmailNotValidError:
        raise HTTPException(status_code=422, detail={"code": "email"}) from None


@router.post("")
def give_account(request: Request, data: StudentIn, db: Session = Depends(get_db)):
    """status: "active" (has a Nezal account with access), "staff" (already a member of staff there: they open
    Campus as staff, not as a student), "invited" (an email asks them to set a password)."""
    _app(request)
    org = _org(db, data.org)
    address = _address(data.email)
    locale = data.locale if data.locale in i18n.LANGUAGES else "en"
    user = db.scalar(select(User).where(func.lower(User.email) == address))
    if user is not None:
        member = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id))
        if member is not None:
            return {"status": "staff" if member.role != "student" else "active", "user_id": str(user.id)}
        db.add(Membership(user_id=user.id, organization_id=org.id, role="student", applications="campus"))
        t = i18n.translator(user.locale or locale)
        mailer.send(address, t("email.student_access.subject", org=org.name),
                    t("email.student_access.body", name=user.full_name, org=org.name, link=f"{get_settings().public_url}/home"))
        db.commit()
        return {"status": "active", "user_id": str(user.id)}
    invite(db, org, address, data.full_name.strip()[:120], "student", None, locale=locale, applications="campus")
    db.commit()
    return {"status": "invited", "user_id": None}


class RemoveIn(BaseModel):
    org: uuid.UUID
    email: str = Field(min_length=3, max_length=254)


@router.post("/remove")
def remove_account(request: Request, data: RemoveIn, db: Session = Depends(get_db)):
    """A student who left: no more access to the university (their Nezal account itself stays theirs)."""
    _app(request)
    org = _org(db, data.org)
    address = _address(data.email)
    now = utcnow()
    for inv in db.scalars(select(Invitation).where(Invitation.organization_id == org.id, Invitation.email == address,
                                                   Invitation.role == "student", Invitation.accepted_at.is_(None),
                                                   Invitation.revoked_at.is_(None))):
        inv.revoked_at = now
    user = db.scalar(select(User).where(func.lower(User.email) == address))
    removed = False
    if user is not None:
        member = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id,
                                                    Membership.role == "student"))
        if member is not None:
            db.delete(member)
            removed = True
    db.commit()
    return {"removed": removed}
