"""Each student's own Nezal account, asked of the account site server to server (with the platform's internal key).

The account site makes them a student member of the university (Campus only, not billed) and emails an invitation
to set a password, or gives access to the Nezal account they already have. Nothing here ever fails a save: when
the account site cannot be reached, the student simply has no account yet and the registrar can try again.
"""

import logging

import httpx

from .config import get_settings
from .models import Student, utcnow

log = logging.getLogger("campus.accounts")


def available() -> bool:
    return len(get_settings().internal_key) >= 32


def give(student: Student) -> str | None:
    """The account status after asking ("invited", "active", "staff"), or None when it could not be asked."""
    s = get_settings()
    if not available() or not student.email:
        return None
    try:
        r = httpx.post(f"{s.identity_internal_url}/internal/students", headers={"X-Nezal-Key": s.internal_key}, timeout=8,
                       json={"org": str(student.org_id), "email": student.email, "full_name": student.full_name})
        r.raise_for_status()
        status = r.json().get("status")
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("no account for student %s: %s", student.reg_number, exc)
        return None
    if status in ("invited", "active", "staff"):
        student.account_status, student.account_at = status, utcnow()
        return status
    return None


def remove(student: Student) -> bool:
    s = get_settings()
    if not available() or not student.email or not student.account_status:
        return False
    try:
        httpx.post(f"{s.identity_internal_url}/internal/students/remove", headers={"X-Nezal-Key": s.internal_key}, timeout=8,
                   json={"org": str(student.org_id), "email": student.email}).raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("student %s still has access: %s", student.reg_number, exc)
        return False
    student.account_status, student.account_at = None, utcnow()
    return True
