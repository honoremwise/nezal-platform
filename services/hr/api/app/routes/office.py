"""Company assets, announcements and reports."""

import csv
import io
import uuid
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import extract, func, or_, select
from sqlalchemy.orm import Session

from .. import richtext
from ..auth import Person, current_person, manager
from ..models import (
    Announcement,
    Asset,
    AssetEvent,
    Contract,
    Employee,
    LeaveRequest,
    LeaveType,
    monthly_salary,
)
from .api import clean, my_employee, problem, tenant_db, today, who
from .employees import current_contract, get_employee

router = APIRouter(prefix="/api")


# ---------- assets ----------

class AssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str | None = Field(default=None, max_length=60)
    serial: str | None = Field(default=None, max_length=80)
    value: int | None = Field(default=None, ge=0, le=10_000_000_000)
    purchased_on: date | None = None
    note: str | None = Field(default=None, max_length=300)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("required")
        return v


def asset_out(a: Asset, events: list | None = None) -> dict:
    data = {"id": str(a.id), "name": a.name, "category": a.category, "serial": a.serial, "value": a.value,
            "purchased_on": a.purchased_on.isoformat() if a.purchased_on else None, "status": a.status,
            "employee_id": str(a.employee_id) if a.employee_id else None,
            "employee": a.employee.full_name if a.employee else None, "note": a.note}
    if events is not None:
        data["events"] = [{"kind": e.kind, "employee": e.employee.full_name if e.employee else None, "on": e.on.isoformat(),
                           "note": e.note, "user_name": e.user_name} for e in events]
    return data


def _asset(db: Session, person: Person, asset_id: uuid.UUID) -> Asset:
    a = db.scalar(select(Asset).where(Asset.id == asset_id, Asset.org_id == person.org_id).with_for_update())
    if a is None:
        raise problem(404, "not_found")
    return a


@router.get("/assets")
def list_assets(status: str = "all", employee_id: uuid.UUID | None = None, person: Person = Depends(current_person),
                db: Session = Depends(tenant_db)):
    """Managers: all assets. Staff: the ones they hold."""
    query = select(Asset).where(Asset.org_id == person.org_id)
    if not person.can_manage:
        mine = my_employee(db, person)
        if mine is None:
            return []
        employee_id = mine.id
    if employee_id is not None:
        query = query.where(Asset.employee_id == employee_id)
    if status in ("available", "assigned", "retired"):
        query = query.where(Asset.status == status)
    return [asset_out(a) for a in db.scalars(query.order_by(Asset.name))]


@router.post("/assets", status_code=201)
def create_asset(data: AssetIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = Asset(org_id=person.org_id, name=data.name, category=clean(data.category), serial=clean(data.serial),
              value=data.value, purchased_on=data.purchased_on, note=clean(data.note), status="available")
    db.add(a)
    db.commit()
    return asset_out(a)


@router.get("/assets/{asset_id}")
def get_asset(asset_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = _asset(db, person, asset_id)
    events = db.scalars(select(AssetEvent).where(AssetEvent.asset_id == a.id).order_by(AssetEvent.created_at.desc()))
    return asset_out(a, list(events))


@router.put("/assets/{asset_id}")
def update_asset(asset_id: uuid.UUID, data: AssetIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = _asset(db, person, asset_id)
    a.name, a.category, a.serial, a.value = data.name, clean(data.category), clean(data.serial), data.value
    a.purchased_on, a.note = data.purchased_on, clean(data.note)
    db.commit()
    return get_asset(asset_id, person, db)


class AssetMoveIn(BaseModel):
    action: Literal["assign", "return", "retire"]
    employee_id: uuid.UUID | None = None
    on: date | None = None
    note: str | None = Field(default=None, max_length=300)


@router.post("/assets/{asset_id}/move")
def move_asset(asset_id: uuid.UUID, data: AssetMoveIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = _asset(db, person, asset_id)
    on = data.on or today()
    if data.action == "assign":
        if a.status != "available":
            raise problem(409, "asset_not_available")
        if data.employee_id is None:
            raise problem(422, "invalid", "employee_id")
        employee = get_employee(db, person, data.employee_id)
        if employee.status != "active":
            raise problem(409, "already_left")
        a.status, a.employee_id = "assigned", employee.id
        db.add(AssetEvent(org_id=person.org_id, asset_id=a.id, kind="assigned", employee_id=employee.id, on=on,
                          note=clean(data.note), user_name=who(person)))
    elif data.action == "return":
        if a.status != "assigned":
            raise problem(409, "asset_not_assigned")
        db.add(AssetEvent(org_id=person.org_id, asset_id=a.id, kind="returned", employee_id=a.employee_id, on=on,
                          note=clean(data.note), user_name=who(person)))
        a.status, a.employee_id = "available", None
    else:
        if a.status == "assigned":
            raise problem(409, "asset_still_assigned")
        a.status = "retired"
        db.add(AssetEvent(org_id=person.org_id, asset_id=a.id, kind="retired", on=on, note=clean(data.note),
                          user_name=who(person)))
    db.commit()
    return get_asset(asset_id, person, db)


# ---------- announcements ----------

class AnnouncementIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=6_000_000)  # formatted text (pictures inside), cleaned
    pinned: bool = False
    email: bool = True  # also email everyone (it is always under everyone's bell)


def announcement_out(a: Announcement) -> dict:
    return {"id": str(a.id), "title": a.title, "body": richtext.show(a.body), "pinned": a.pinned, "user_name": a.user_name,
            "created_at": a.created_at.isoformat()}


@router.get("/announcements")
def list_announcements(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    rows = db.scalars(select(Announcement).where(Announcement.org_id == person.org_id)
                      .order_by(Announcement.pinned.desc(), Announcement.created_at.desc()).limit(50))
    return [announcement_out(a) for a in rows]


@router.post("/announcements", status_code=201)
def post_announcement(data: AnnouncementIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    body = richtext.clean(data.body)
    if richtext.is_empty(body) or len(richtext.plain(body)) > 5000:
        raise problem(422, "required" if richtext.is_empty(body) else "too_long", "body")
    a = Announcement(org_id=person.org_id, title=data.title.strip(), body=body, pinned=data.pinned,
                     user_name=who(person))
    db.add(a)
    db.flush()
    from .. import notify
    from ..models import Business

    slug = db.get(Business, person.org_id).slug
    text = f"{richtext.plain(a.body)}\n\n{notify.link(slug, '/news')}"
    for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.status == "active", Employee.email.is_not(None))):
        key = f"announce:{a.id}:{e.id}"
        if data.email:
            notify.queue(db, person.org_id, e.email, f"Announcement: {a.title}", text, "announcement", key)
        else:
            notify.bell(db, person.org_id, e.email, f"Announcement: {a.title}", text, "announcement", key)
    db.commit()
    return announcement_out(a)


@router.delete("/announcements/{announcement_id}", status_code=204)
def delete_announcement(announcement_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    a = db.scalar(select(Announcement).where(Announcement.id == announcement_id, Announcement.org_id == person.org_id))
    if a is not None:
        db.delete(a)
        db.commit()


# ---------- reports ----------

def _csv(name: str, header: list[str], rows: list[list]) -> Response:
    out = io.StringIO()
    out.write("﻿")  # lets Excel read accents correctly
    w = csv.writer(out)
    w.writerow(header)
    w.writerows(rows)
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


@router.get("/reports/turnover")
def turnover(year: int | None = None, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """People hired and leaving each month, and the headcount at each month's end."""
    year = year or today().year
    rows = []
    for month in range(1, 13):
        first = date(year, month, 1)
        last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        hired = db.scalar(select(func.count()).select_from(Employee).where(
            Employee.org_id == person.org_id, Employee.hire_date >= first, Employee.hire_date <= last))
        left = db.scalar(select(func.count()).select_from(Employee).where(
            Employee.org_id == person.org_id, Employee.left_on >= first, Employee.left_on <= last))
        headcount = db.scalar(select(func.count()).select_from(Employee).where(
            Employee.org_id == person.org_id, Employee.hire_date <= last,
            or_(Employee.left_on.is_(None), Employee.left_on > last)))
        rows.append({"month": first.strftime("%Y-%m"), "hired": int(hired), "left": int(left), "headcount": int(headcount)})
    leavers = sum(r["left"] for r in rows)
    average = sum(r["headcount"] for r in rows) / 12
    return {"year": year, "months": rows, "turnover_percent": round(100 * leavers / average, 1) if average else None}


@router.get("/reports/{kind}.csv")
def report_csv(kind: Literal["employees", "leave", "assets"], year: int | None = None, person: Person = Depends(manager),
               db: Session = Depends(tenant_db)):
    if kind == "employees":
        rows = []
        for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id).order_by(Employee.number)):
            c = current_contract(db, e.id)
            rows.append([e.code, e.first_name, e.last_name, e.gender or "", e.department.name if e.department else "",
                         e.job_title or "", e.manager.full_name if e.manager else "", e.hire_date.isoformat(), e.status,
                         e.left_on.isoformat() if e.left_on else "", c.kind if c else "",
                         (monthly_salary(c) if c and c.pay_basis == "salary" else (c.gross_salary if c else "")) if person.can("read_pay") else "",
                         e.phone or "", e.email or ""])
        return _csv("nezal-employees", ["code", "first_name", "last_name", "gender", "department", "job_title", "reports_to",
                                         "hired", "status", "left_on", "contract", "gross_salary", "phone", "email"], rows)
    if kind == "leave":
        year = year or today().year
        rows = [[r.employee.code, r.employee.full_name, r.leave_type.name, r.start_date.isoformat(), r.end_date.isoformat(),
                 r.days, r.status, r.decided_by_name or ""]
                for r in db.scalars(select(LeaveRequest).where(
                    LeaveRequest.org_id == person.org_id, extract("year", LeaveRequest.start_date) == year)
                    .order_by(LeaveRequest.start_date))]
        return _csv(f"nezal-leave-{year}", ["code", "employee", "type", "from", "to", "days", "status", "decided_by"], rows)
    rows = [[a.name, a.category or "", a.serial or "", a.value if a.value is not None else "", a.status,
             a.employee.full_name if a.employee else ""]
            for a in db.scalars(select(Asset).where(Asset.org_id == person.org_id).order_by(Asset.name))]
    return _csv("nezal-assets", ["name", "category", "serial", "value", "status", "held_by"], rows)
