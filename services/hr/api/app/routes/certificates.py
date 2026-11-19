"""Training certificates: a one-page PDF for each completed training, with a code anyone can check on the
company's public verify page (e.g. an employer, an inspector), without signing in."""

import hashlib
import hmac
import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify, pdf
from ..auth import Person, current_person
from ..config import get_settings
from ..db import tenant_session
from ..models import Business, Enrollment, Training
from .api import my_employee, problem, tenant_db
from .hiring import _public_business

router = APIRouter(prefix="/api")


def code_for(training_id: uuid.UUID | str) -> str:
    digest = hmac.new(get_settings().secret_key.encode(), f"certificate:{training_id}".encode(), hashlib.sha256).hexdigest()
    return digest[:12].upper()


def verify_url(slug: str, t: Training) -> str:
    return notify.link(slug, f"/verify/{t.id}/{code_for(t.id)}")


def certificate(db: Session, t: Training) -> bytes:
    business = db.get(Business, t.org_id)
    e, c = t.employee, t.course
    score = db.scalar(select(Enrollment.best_score).where(Enrollment.course_id == c.id, Enrollment.employee_id == e.id))
    p = pdf.Page((842.0, 595.0))  # A4 landscape
    navy, green, grey = (0.075, 0.125, 0.23), (0.043, 0.478, 0.361), (0.4, 0.44, 0.52)
    p.color(*navy, stroke=True).rect(24, 24, 794, 547, 3)
    p.color(*green, stroke=True).rect(34, 34, 774, 527, 0.8)
    p.color(*grey).text(421, 92, business.name.upper(), 12, bold=True, align="center")
    p.color(*navy).text(421, 150, "Certificate of completion", 34, bold=True, align="center")
    p.color(*grey).text(421, 196, "This certifies that", 13, align="center")
    p.color(*navy).text(421, 246, e.full_name, 30, bold=True, align="center")
    p.color(*green, stroke=True).line(250, 262, 592, 262, 1)
    p.color(*grey).text(421, 296, "has successfully completed the training", 13, align="center")
    p.color(*navy)
    y = p.paragraph(121, 332, c.name, 20, max_width=600, bold=True, align="center")
    details = [f"Completed on {t.completed_on:%d %B %Y}"]
    if t.expires_on:
        details.append(f"valid until {t.expires_on:%d %B %Y}")
    if score is not None and c.questions:
        details.append(f"quiz score {score}%")
    p.color(*grey).text(421, max(y + 10, 372), " · ".join(details), 12, align="center")
    p.color(*navy, stroke=True).line(120, 488, 330, 488, 0.8)
    p.color(*navy).text(225, 506, business.name, 10, align="center")
    p.color(*grey).text(225, 520, "Issued with Nezal HR", 8, align="center")
    p.color(*navy).text(722, 482, f"Certificate no. {str(t.id)[:8].upper()}", 9, bold=True, align="right")
    p.color(*grey).text(722, 498, f"Check code {code_for(t.id)}", 9, align="right")
    p.text(722, 514, verify_url(business.slug, t), 8, align="right")
    return pdf.build([p], f"Certificate - {c.name} - {e.full_name}")


@router.get("/trainings/{training_id}/certificate.pdf")
def certificate_pdf(training_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    t = db.scalar(select(Training).where(Training.id == training_id, Training.org_id == person.org_id))
    if t is None:
        raise problem(404, "not_found")
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None or mine.id != t.employee_id:
            raise problem(404, "not_found")
    name = "".join(ch for ch in f"{t.course.name}-{t.employee.full_name}" if ch.isalnum() or ch in "-_ ").strip().replace(" ", "-")[:80]
    return Response(certificate(db, t), media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="certificate-{name or "training"}.pdf"', "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store"})


@router.get("/public/certificates/{training_id}/{code}")
def verify(training_id: uuid.UUID, code: str, request: Request):
    """Anyone with the code can check a certificate: who, which training, when, and whether it is still valid."""
    org_id = _public_business(request)
    if not hmac.compare_digest(code.upper()[:12], code_for(training_id)):
        raise problem(404, "not_found")
    with tenant_session(org_id) as db:
        t = db.scalar(select(Training).where(Training.id == training_id, Training.org_id == org_id))
        if t is None:
            raise problem(404, "not_found")
        from .api import today
        return {"business": db.get(Business, org_id).name, "employee": t.employee.full_name, "course": t.course.name,
                "completed_on": t.completed_on.isoformat(), "expires_on": t.expires_on.isoformat() if t.expires_on else None,
                "valid": t.expires_on is None or t.expires_on >= today()}
