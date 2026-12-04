"""/api: shared helpers, health, and who is signed in."""

from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..config import get_settings
from ..db import session_for

router = APIRouter(prefix="/api")

# Applications with a web address of their own; the others are not open yet.
WEB_APPLICATIONS = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


class Problem(HTTPException):
    pass


def problem(status: int, code: str, field: str | None = None) -> HTTPException:
    """An error the screens can explain: {"code": ..., "field": ...}."""
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {})})


def clean(text: str | None) -> str | None:
    """Trimmed text, or None when empty."""
    text = (text or "").strip()
    return text or None


def tenant_db(person: Person = Depends(current_person)) -> Iterator[Session]:
    yield from session_for(person.org_id)


def who(person: Person) -> str:
    return (person.name or person.email)[:120]


def applications(person: Person) -> list[dict]:
    settings = get_settings()
    codes = [c for c in person.my_apps if c in WEB_APPLICATIONS] or [settings.application_code]
    return [{"code": c, "url": f"{settings.public_scheme}://{c}.{person.org_slug}.{settings.base_domain}/",
             "current": c == settings.application_code} for c in codes]


@router.get("/health")
def health():
    from sqlalchemy import text

    from ..db import SessionLocal
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=503, detail={"code": "database_unreachable"}) from None
    return {"ok": True}


@router.get("/me")
def me(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from .offices import offices_of
    return {
        "offices": offices_of(db, person),
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug},
        "role": person.role, "is_admin": person.can_manage, "app_role": person.app_role,
        "expires": person.expires,
    }
