"""/api: the business's own data. Every query is for the signed-in person's business."""

import uuid
from collections.abc import Iterator
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import richtext
from ..config import get_settings
from ..auth import Person, current_person, manager
from ..db import session_for
from ..models import Business, Department, Employee, monthly_salary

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


def rich(value: str | None, limit: int, field: str) -> str | None:
    """Formatted text from the editor, cleaned; None when empty; refused when its words are longer than limit."""
    text = richtext.clean(value)
    if richtext.is_empty(text):
        return None
    if len(richtext.plain(text)) > limit:
        raise problem(422, "too_long", field)
    return text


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
WEB_APPLICATIONS = ("pos", "hr", "servicedesk", "campus", "tasks", "projects", "finance")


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
        "photo": f"/api/employees/{employee.id}/photo?v={int(employee.photo_at.timestamp())}" if employee and employee.photo_at else None,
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
    """A change leaves out what it does not touch (turning a department off sends only name and is_active)."""
    name: str = Field(min_length=1, max_length=80)
    is_active: bool = True
    code: str | None = Field(default=None, max_length=20)
    cost_centre: str | None = Field(default=None, max_length=40)
    location: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=6_000_000)  # formatted text (pictures inside)
    parent_id: uuid.UUID | None = None
    head_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def _department(d: Department, count: int = 0, names: dict | None = None, heads: dict | None = None) -> dict:
    names = names or {}
    heads = heads or {}
    return {"id": str(d.id), "name": d.name, "is_active": d.is_active, "employees": count, "code": d.code,
            "cost_centre": d.cost_centre, "location": d.location, "description": richtext.show(d.description),
            "parent_id": str(d.parent_id) if d.parent_id else None, "parent": names.get(d.parent_id),
            "head_id": str(d.head_id) if d.head_id else None, "head": heads.get(d.head_id)}


def department_rows(db: Session, org_id) -> tuple[list[Department], dict, dict, dict]:
    rows = db.scalars(select(Department).where(Department.org_id == org_id).order_by(Department.name)).all()
    counts = dict(db.execute(select(Employee.department_id, func.count()).where(
        Employee.org_id == org_id, Employee.status == "active").group_by(Employee.department_id)).all())
    names = {d.id: d.name for d in rows}
    head_ids = [d.head_id for d in rows if d.head_id]
    heads = {e.id: e.full_name for e in db.scalars(select(Employee).where(Employee.id.in_(head_ids)))} if head_ids else {}
    return rows, counts, names, heads


@router.get("/departments")
def list_departments(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows, counts, names, heads = department_rows(db, person.org_id)
    return [_department(d, counts.get(d.id, 0), names, heads) for d in rows]


def get_department(db: Session, person: Person, department_id: uuid.UUID) -> Department:
    found = db.scalar(select(Department).where(Department.id == department_id, Department.org_id == person.org_id))
    if found is None:
        raise problem(404, "not_found", "department_id")
    return found


def below(db: Session, org_id, department_ids) -> set:
    """These departments and every department under them."""
    found = set(department_ids)
    todo = list(found)
    while todo:
        children = db.scalars(select(Department.id).where(Department.org_id == org_id, Department.parent_id.in_(todo))).all()
        todo = [c for c in children if c not in found]
        found.update(todo)
    return found


def _taken(db: Session, person: Person, name: str, exclude=None) -> bool:
    query = select(Department.id).where(Department.org_id == person.org_id, func.lower(Department.name) == name.lower())
    if exclude is not None:
        query = query.where(Department.id != exclude)
    return db.scalar(query) is not None


def _apply_department(db: Session, person: Person, d: Department, data: DepartmentIn) -> None:
    if _taken(db, person, data.name, exclude=d.id):
        raise problem(409, "name_taken", "name")
    d.name, d.is_active = data.name, data.is_active
    given = data.model_fields_set
    for field in ("code", "cost_centre", "location"):
        if field in given:
            setattr(d, field, clean(getattr(data, field)))
    if "description" in given:
        d.description = rich(data.description, 500, "description")
    if "code" in given and d.code:
        d.code = d.code.upper()
        clash = db.scalar(select(Department.id).where(Department.org_id == person.org_id, func.upper(Department.code) == d.code,
                                                      Department.id != d.id))
        if clash:
            raise problem(409, "code_taken", "code")
    if "parent_id" in given:
        if data.parent_id is not None:
            get_department(db, person, data.parent_id)
            if d.id is not None and data.parent_id in below(db, person.org_id, [d.id]):
                raise problem(422, "parent_loop", "parent_id")  # a department cannot sit under itself
        d.parent_id = data.parent_id
    if "head_id" in given:
        if data.head_id is not None:
            head = db.scalar(select(Employee).where(Employee.id == data.head_id, Employee.org_id == person.org_id))
            if head is None or head.status != "active":
                raise problem(422, "invalid", "head_id")
        d.head_id = data.head_id


def next_cost_centre(db: Session, org_id, name: str) -> str:
    """CC-, the first two letters of the name and the company's next number: CC-IT-001, then CC-MA-002 (Management)..."""
    import re
    import unicodedata
    letters = "".join(ch for ch in unicodedata.normalize("NFKD", name) if ch.isascii() and ch.isalpha()).upper()
    prefix = (letters[:2] or "CC").ljust(2, "X")
    numbers = [int(m.group(1)) for cc in db.scalars(select(Department.cost_centre).where(
        Department.org_id == org_id, Department.cost_centre.is_not(None))) if (m := re.fullmatch(r"CC-[A-Z]{2}-(\d+)", cc.upper()))]
    return f"CC-{prefix}-{max(numbers, default=0) + 1:03d}"


@router.post("/departments", status_code=201)
def create_department(data: DepartmentIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """A top-level department left without a cost centre is given one (CC-, first two letters of the name, the
    next number). A department under another uses the cost centre above it unless it has its own."""
    department = Department(org_id=person.org_id, name=data.name, is_active=data.is_active)
    _apply_department(db, person, department, data)
    if not department.cost_centre and department.parent_id is None:
        department.cost_centre = next_cost_centre(db, person.org_id, department.name)
    db.add(department)
    db.commit()
    rows, counts, names, heads = department_rows(db, person.org_id)
    return _department(department, counts.get(department.id, 0), names, heads)


@router.post("/departments/cost-centres")
def fill_cost_centres(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """Give a cost centre to every top-level department without one, oldest first. Those already set stay, and
    departments under another keep using the one above them."""
    if not person.can("settings"):
        raise problem(403, "forbidden")
    filled = []
    for d in db.scalars(select(Department).where(Department.org_id == person.org_id, Department.cost_centre.is_(None),
                                               Department.parent_id.is_(None)).order_by(Department.created_at, Department.name)):
        d.cost_centre = next_cost_centre(db, person.org_id, d.name)
        db.flush()
        filled.append({"name": d.name, "cost_centre": d.cost_centre})
    db.commit()
    return {"filled": filled}


@router.patch("/departments/{department_id}")
def update_department(department_id: uuid.UUID, data: DepartmentIn, person: Person = Depends(manager),
                      db: Session = Depends(tenant_db)):
    department = get_department(db, person, department_id)
    _apply_department(db, person, department, data)
    db.commit()
    rows, counts, names, heads = department_rows(db, person.org_id)
    return _department(department, counts.get(department.id, 0), names, heads)


@router.get("/departments/{department_id}")
def department_detail(department_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """One department: its people, the departments under it, its open jobs, and (for pay roles) what its people
    cost a month on their current contracts."""
    from ..models import Contract, Job, Position
    from .employees import current_contract, pay_group_of

    d = get_department(db, person, department_id)
    rows, counts, names, heads = department_rows(db, person.org_id)
    people = db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.department_id == d.id,
                                               Employee.status == "active").order_by(Employee.first_name, Employee.last_name)).all()
    out = _department(d, counts.get(d.id, 0), names, heads)
    out["people"] = [{"id": str(e.id), "name": e.full_name, "code": e.code, "job_title": e.job_title,
                      "is_head": e.id == d.head_id} for e in people]
    out["children"] = [_department(c, counts.get(c.id, 0), names, heads) for c in rows if c.parent_id == d.id]
    out["jobs"] = [{"id": str(j.id), "title": j.title} for j in db.scalars(select(Job).where(
        Job.org_id == person.org_id, Job.department_id == d.id, Job.status == "open").order_by(Job.title))]
    out["positions"] = db.scalar(select(func.count()).select_from(Position).where(
        Position.org_id == person.org_id, Position.department_id == d.id, Position.is_active.is_(True))) or 0
    if person.can("read_pay"):
        from .payroll import decimals

        cost: dict[str, int] = {}
        places: dict[str, int] = {}
        for e in people:
            c: Contract | None = current_contract(db, e.id)
            g = pay_group_of(db, e)
            if c is not None and c.pay_basis == "salary" and g is not None:
                cost[g.currency] = cost.get(g.currency, 0) + ((monthly_salary(c) if c.pay_basis == "salary" else c.gross_salary) or 0)
                places[g.currency] = decimals(g)
        out["monthly_cost"] = [{"currency": k, "amount": v, "decimals": places[k]} for k, v in sorted(cost.items())]
    return out
