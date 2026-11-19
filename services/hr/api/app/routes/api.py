"""/api: the business's own data. Every query is for the signed-in person's business."""

import uuid
from collections.abc import Iterator
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..auth import Person, current_person, manager
from ..db import session_for
from ..models import Business, Department, Employee

router = APIRouter(prefix="/api")

try:
    from zoneinfo import ZoneInfo

    TIMEZONE = ZoneInfo("Africa/Kigali")
except Exception:  # pragma: no cover
    TIMEZONE = None


def today() -> date:
    return datetime.now(TIMEZONE).date()


def tenant_db(person: Person = Depends(current_person)) -> Iterator[Session]:
    for db in session_for(person.org_id):
        db.info["actor"] = (person.name, person.email)  # for the change history
        yield db


def problem(status: int, code: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, **({"field": field} if field else {})})


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def who(person: Person) -> str:
    return person.name[:120] or person.email[:120]


def my_employee(db: Session, person: Person) -> Employee | None:
    """The employee record of the signed-in person (matched by their Nezal email)."""
    if not person.email:
        return None
    return db.scalar(select(Employee).where(Employee.org_id == person.org_id,
                                            func.lower(Employee.email) == person.email.lower(),
                                            Employee.status == "active"))


# Applications with a web address of their own; the others are not open yet.
WEB_APPLICATIONS = ("pos", "hr")


def applications(person: Person) -> list[dict]:
    """The application switcher: the Nezal applications this person may open here, and their addresses."""
    settings = get_settings()
    codes = [c for c in person.my_apps if c in WEB_APPLICATIONS] or [settings.application_code]
    return [{"code": c, "url": f"{settings.public_scheme}://{c}.{person.org_slug}.{settings.base_domain}/",
             "current": c == settings.application_code} for c in codes]


@router.get("/health")
def health():
    """For docker and uptime checks: the API answers and its database too."""
    from sqlalchemy import text

    from ..db import SessionLocal

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001  (any database failure means "not healthy")
        raise HTTPException(status_code=503, detail={"code": "database_unreachable"}) from None
    return {"ok": True}


@router.get("/me")
def me(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    employee = my_employee(db, person)
    return {
        "applications": applications(person),
        "user": {"id": str(person.user_id), "name": person.name, "email": person.email, "locale": person.locale},
        "business": {"id": str(person.org_id), "name": person.org_name, "slug": person.org_slug},
        "role": person.role,
        "can_manage": person.can_manage,
        "hr_role": person.hr_role or person.base_role,
        "permissions": [p for p in ("people", "pay", "read_pay", "settings", "write") if person.can(p)],
        "employee_id": str(employee.id) if employee else None,
        "expires": person.expires,
    }


# ---------- business settings ----------

class SettingsIn(BaseModel):
    work_days: list[int] = Field(min_length=1, max_length=7)
    annual_leave_days: int = Field(ge=0, le=60)
    emails_enabled: bool | None = None  # left out: unchanged
    two_person_payroll: bool | None = None
    confirm_payment_changes: bool | None = None
    hr_email: str | None = Field(default=None, max_length=254)  # left out: unchanged; "" clears it

    @field_validator("work_days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("1-7")
        return sorted(set(v))


def settings_out(b: Business) -> dict:
    return {"name": b.name, "work_days": sorted(b.working_days), "annual_leave_days": b.annual_leave_days,
            "emails_enabled": b.emails_enabled, "hr_email": b.hr_email, "two_person_payroll": b.two_person_payroll,
            "confirm_payment_changes": b.confirm_payment_changes}


@router.get("/settings")
def get_settings_(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    return settings_out(db.get(Business, person.org_id))


@router.put("/settings")
def put_settings(data: SettingsIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    business = db.get(Business, person.org_id)
    business.work_days = ",".join(str(d) for d in data.work_days)
    business.annual_leave_days = data.annual_leave_days
    if data.emails_enabled is not None:
        business.emails_enabled = data.emails_enabled
    if data.two_person_payroll is not None:
        business.two_person_payroll = data.two_person_payroll
    if data.confirm_payment_changes is not None:
        business.confirm_payment_changes = data.confirm_payment_changes
    if data.hr_email is not None:
        address = data.hr_email.strip()
        if address:
            from email_validator import EmailNotValidError, validate_email
            try:
                address = validate_email(address, check_deliverability=False).normalized
            except EmailNotValidError:
                raise problem(422, "invalid_email", "hr_email") from None
        business.hr_email = address or None
    db.commit()
    return settings_out(business)


@router.get("/emails")
def sent_emails(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """The last emails Nezal HR sent for this company (notices and reminders)."""
    from ..models import EmailLog
    rows = db.scalars(select(EmailLog).where(EmailLog.org_id == person.org_id).order_by(EmailLog.created_at.desc()).limit(200))
    return [{"id": str(e.id), "kind": e.kind, "to": e.to, "subject": e.subject, "created_at": e.created_at.isoformat()} for e in rows]


# ---------- departments ----------

class DepartmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _department(d: Department, count: int = 0) -> dict:
    return {"id": str(d.id), "name": d.name, "is_active": d.is_active, "employees": count}


@router.get("/departments")
def list_departments(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    counts = dict(db.execute(select(Employee.department_id, func.count()).where(
        Employee.org_id == person.org_id, Employee.status == "active").group_by(Employee.department_id)).all())
    rows = db.scalars(select(Department).where(Department.org_id == person.org_id).order_by(Department.name))
    return [_department(d, counts.get(d.id, 0)) for d in rows]


def get_department(db: Session, person: Person, department_id: uuid.UUID) -> Department:
    found = db.scalar(select(Department).where(Department.id == department_id, Department.org_id == person.org_id))
    if found is None:
        raise problem(404, "not_found", "department_id")
    return found


def _taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(Department.id).where(Department.org_id == person.org_id, func.lower(Department.name) == name.lower())
    if exclude is not None:
        query = query.where(Department.id != exclude)
    return db.scalar(query) is not None


@router.post("/departments", status_code=201)
def create_department(data: DepartmentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    if _taken(db, person, data.name):
        raise problem(409, "name_taken", "name")
    department = Department(org_id=person.org_id, name=data.name, is_active=data.is_active)
    db.add(department)
    db.commit()
    return _department(department)


@router.patch("/departments/{department_id}")
def update_department(department_id: uuid.UUID, data: DepartmentIn, person: Person = Depends(manager),
                      db: Session = Depends(tenant_db)):
    department = get_department(db, person, department_id)
    if _taken(db, person, data.name, exclude=department.id):
        raise problem(409, "name_taken", "name")
    department.name, department.is_active = data.name, data.is_active
    db.commit()
    return _department(department)
