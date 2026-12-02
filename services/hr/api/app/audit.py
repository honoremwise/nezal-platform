"""Change history and access log.

Every change to the records that matter (people, contracts, positions, pay components and groups, charges,
benefits, salary scales, payroll status, settings, roles) is written down as it is saved: who, when, and each
field from what to what. Nothing has to remember to log: it happens on every save of a session that knows
who is acting (requests do; the daily job acts as "Nezal HR").

Looking at someone's sensitive data (their record, documents, payslips, pay history) is logged too, so a person
can be told who saw their data.
"""

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import event, inspect, select
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import (
    AccessLog,
    BenefitEnrollment,
    BenefitPlan,
    Business,
    ChangeLog,
    Contract,
    CustomField,
    Department,
    Employee,
    EmployeeCharge,
    HrRole,
    LeaveType,
    PayChange,
    PayGroup,
    PayItem,
    PayrollRun,
    Position,
    PositionItem,
    ScaleValue,
    utcnow,
)

TRACKED = {
    Employee: "employee", Contract: "contract", Position: "position", PositionItem: "position_component", PayItem: "pay_component",
    PayGroup: "pay_group", EmployeeCharge: "charge", BenefitPlan: "benefit_plan", BenefitEnrollment: "benefit_member",
    ScaleValue: "salary_scale", PayrollRun: "payroll", CustomField: "custom_field", HrRole: "hr_role", Department: "department",
    LeaveType: "leave_type", Business: "settings", PayChange: "pay_change",
}
SKIP = {"created_at", "updated_at", "data", "cv_data", "photo", "payslip_logo", "id", "org_id"}
MASK = {"bank_account", "momo_number", "national_id", "tin", "rssb_number"}
# Entities and fields about pay: shown only to people who may see pay.
PAY_ENTITIES = {"contract", "position", "position_component", "pay_component", "pay_group", "charge", "benefit_plan",
                "benefit_member", "salary_scale", "payroll", "pay_change", "payslip"}


def _plain(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (Decimal, uuid.UUID)):
        return str(value)
    if isinstance(value, (list, dict)):
        return value
    return str(value)


def _masked(field: str, value):
    if field in MASK and value:
        text = str(value)
        return "•" * max(0, len(text) - 4) + text[-4:]
    return _plain(value)


def _label(obj) -> str | None:
    for attr in ("full_name", "name", "title", "label", "email"):
        value = getattr(obj, attr, None)
        if isinstance(value, str) and value:
            return value[:200]
    if isinstance(obj, PayrollRun):
        return f"{obj.period_start} – {obj.period_end}"
    return None


def _employee_of(obj) -> uuid.UUID | None:
    if isinstance(obj, Employee):
        return obj.id
    return getattr(obj, "employee_id", None)


@event.listens_for(SessionLocal, "before_flush")
def _record(session: Session, _context, _instances) -> None:
    actor = session.info.get("actor")
    if actor is None:
        return
    name, email = actor
    rows = []
    for obj in list(session.new):
        entity = TRACKED.get(type(obj))
        if entity is None:
            continue
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        values = {}
        for attr in inspect(obj).mapper.column_attrs:
            key = attr.key
            if key in SKIP:
                continue
            value = getattr(obj, key, None)
            if value not in (None, "", [], {}):
                values[key] = [None, _masked(key, value)]
        rows.append((obj, entity, "created", values))
    for obj in list(session.dirty):
        entity = TRACKED.get(type(obj))
        if entity is None or not session.is_modified(obj, include_collections=False):
            continue
        changes = {}
        state = inspect(obj)
        for attr in state.mapper.column_attrs:
            key = attr.key
            if key in SKIP:
                continue
            history = state.attrs[key].history
            if history.has_changes():
                old = history.deleted[0] if history.deleted else None
                new = history.added[0] if history.added else None
                if _plain(old) != _plain(new):
                    changes[key] = [_masked(key, old), _masked(key, new)]
        if changes:
            rows.append((obj, entity, "changed", changes))
    for obj in list(session.deleted):
        entity = TRACKED.get(type(obj))
        if entity is not None:
            rows.append((obj, entity, "deleted", {}))
    for obj, entity, action, changes in rows:
        org_id = obj.id if isinstance(obj, Business) else getattr(obj, "org_id", None)
        if org_id is None:
            continue
        session.add(ChangeLog(org_id=org_id, entity=entity, entity_id=str(obj.id), employee_id=_employee_of(obj), action=action,
                              changes=changes, label=_label(obj), user_name=name[:120], user_email=(email or "")[:254] or None))


def viewed(db: Session, person, employee_id: uuid.UUID, what: str) -> None:
    """Note that this person looked at someone else's sensitive data (once per 10 minutes and kind)."""
    from .routes.api import my_employee

    mine = my_employee(db, person)
    if mine is not None and mine.id == employee_id:
        return
    since = utcnow() - timedelta(minutes=10)
    if db.scalar(select(AccessLog.id).where(AccessLog.org_id == person.org_id, AccessLog.employee_id == employee_id,
                                            AccessLog.user_email == person.email, AccessLog.what == what,
                                            AccessLog.created_at >= since).limit(1)):
        return
    db.add(AccessLog(org_id=person.org_id, employee_id=employee_id, what=what, user_name=person.name[:120], user_email=person.email))
    db.commit()
