"""Clocking in at the gate: a screen at each site shows a QR code that changes every 30 seconds; employees scan it
with their phone (signed in to Nezal HR) and the phone's location must be within the site's radius.

- The code is signed with the site's secret and the 30-second window, so a photo of it stops working within a minute.
- The phone's location is checked against the site (distance minus the phone's own accuracy, which must be fair).
- The first accepted scan of the day is the arrival, later ones the leaving time: the attendance sheet and the
  timesheets of people paid by the hour use them. Every scan, refused or not, is kept with the reason.
- Only the place of the scan is used, at the moment of the scan; nothing follows the person.
"""

import hashlib
import hmac
import io
import math
import secrets
import time as clock
import uuid
from datetime import datetime, time, timedelta

import segno
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..auth import Person, business_slug, current_person, manager
from ..db import tenant_session
from ..models import Attendance, Business, GateScan, Site, utcnow
from .api import TIMEZONE, clean, my_employee, problem, tenant_db

router = APIRouter(prefix="/api")

WINDOW = 30  # seconds a code shows
GRACE_WINDOWS = 1  # the previous code still works (the person was walking up)
WORST_ACCURACY = 150  # metres: a phone less sure of where it is cannot clock in
AGAIN_AFTER = timedelta(minutes=2)  # a second scan right away is the same one


# ---------- codes ----------

def _window(at: float | None = None) -> int:
    return int((at if at is not None else clock.time()) // WINDOW)


def code_for(site: Site, window: int) -> str:
    mac = hmac.new(site.secret.encode(), f"{site.id}:{window}".encode(), hashlib.sha256).hexdigest()[:20]
    return f"{site.id}.{window}.{mac}"


def read_code(code: str) -> tuple[uuid.UUID, int, str] | None:
    try:
        site_id, window, mac = code.split(".")
        return uuid.UUID(site_id), int(window), mac
    except ValueError:
        return None


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Metres between two points on the Earth (haversine)."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


# ---------- sites (managers) ----------

class SiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=150, ge=20, le=2000)
    is_active: bool = True


def site_out(s: Site) -> dict:
    return {"id": str(s.id), "name": s.name, "latitude": s.latitude, "longitude": s.longitude, "radius_m": s.radius_m,
            "is_active": s.is_active, "gate_url": f"/gate/{s.gate_token}"}


def _site(db: Session, person: Person, site_id: uuid.UUID) -> Site:
    s = db.get(Site, site_id)
    if s is None or s.org_id != person.org_id:
        raise problem(404, "not_found")
    return s


@router.get("/sites")
def list_sites(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    return [site_out(s) for s in db.scalars(select(Site).where(Site.org_id == person.org_id).order_by(Site.name))]


@router.post("/sites", status_code=201)
def create_site(data: SiteIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = Site(org_id=person.org_id, name=clean(data.name), latitude=data.latitude, longitude=data.longitude,
             radius_m=data.radius_m, is_active=data.is_active, secret=secrets.token_hex(32),
             gate_token=secrets.token_urlsafe(32))
    db.add(s)
    db.commit()
    return site_out(s)


@router.put("/sites/{site_id}")
def update_site(site_id: uuid.UUID, data: SiteIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    s = _site(db, person, site_id)
    s.name, s.latitude, s.longitude = clean(data.name), data.latitude, data.longitude
    s.radius_m, s.is_active = data.radius_m, data.is_active
    db.commit()
    return site_out(s)


@router.post("/sites/{site_id}/new-link")
def new_gate_link(site_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    """A new private link for the gate screen (and new codes): the old screen link stops working."""
    s = _site(db, person, site_id)
    s.gate_token, s.secret = secrets.token_urlsafe(32), secrets.token_hex(32)
    db.commit()
    return site_out(s)


@router.get("/sites/{site_id}/scans")
def site_scans(site_id: uuid.UUID, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    _site(db, person, site_id)
    rows = db.scalars(select(GateScan).where(GateScan.site_id == site_id).order_by(GateScan.at.desc()).limit(100)).all()
    return [{"at": g.at.isoformat(), "employee_id": str(g.employee_id), "direction": g.direction, "accepted": g.accepted,
             "reason": g.reason, "distance_m": g.distance_m} for g in rows]


# ---------- the gate screen (no sign-in: the private link is the key) ----------

def _gate(request: Request, token: str) -> tuple[uuid.UUID, Site, str]:
    slug = business_slug(request)
    if slug is None or len(token) < 20:
        raise problem(404, "not_found")
    with tenant_session("") as db:
        org_id = db.scalar(text("SELECT business_id_for_slug(:s)"), {"s": slug})
    if org_id is None:
        raise problem(404, "not_found")
    with tenant_session(org_id) as db:
        s = db.scalar(select(Site).where(Site.gate_token == token, Site.is_active.is_(True)))
        b = db.get(Business, org_id)
        if s is None or b is None:
            raise problem(404, "not_found")
        db.expunge(s)
        return org_id, s, b.name


@router.get("/public/gate/{token}")
def gate_screen(token: str, request: Request):
    _, s, company = _gate(request, token)
    window = _window()
    return {"site": s.name, "company": company, "code": code_for(s, window),
            "changes_in": WINDOW - int(clock.time() % WINDOW)}


@router.get("/public/gate/{token}/qr.svg")
def gate_qr(token: str, request: Request):
    """The QR code for now: a link to Nezal HR's clock page with the signed code."""
    _, s, _ = _gate(request, token)
    host = request.headers.get("host", "")
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    url = f"{scheme}://{host}/clock?c={code_for(s, _window())}"
    out = io.BytesIO()
    segno.make(url, error="m").save(out, kind="svg", scale=10, border=2, dark="#13203B")
    return Response(out.getvalue(), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


# ---------- clocking in (the employee's phone) ----------

class ClockIn(BaseModel):
    code: str = Field(max_length=120)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy: float | None = Field(default=None, ge=0, le=100_000)


@router.post("/clock")
def clock_in(data: ClockIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = my_employee(db, person)
    if e is None:
        raise problem(403, "not_an_employee")
    parsed = read_code(data.code.strip())
    s = db.get(Site, parsed[0]) if parsed else None
    if parsed is None or s is None or s.org_id != person.org_id or not s.is_active:
        raise problem(400, "gate_code_unknown")
    now = utcnow()

    def refuse(reason: str, distance: float | None = None):
        db.add(GateScan(org_id=person.org_id, site_id=s.id, employee_id=e.id, at=now, direction="in", accepted=False,
                        reason=reason, distance_m=round(distance) if distance is not None else None,
                        accuracy_m=round(data.accuracy) if data.accuracy is not None else None))
        db.commit()
        raise problem(400, reason)

    _, window, mac = parsed
    current = _window()
    if not (current - GRACE_WINDOWS <= window <= current) or not hmac.compare_digest(code_for(s, window).split(".")[2], mac):
        refuse("gate_code_old")
    if data.latitude is None or data.longitude is None or data.accuracy is None:
        refuse("location_needed")
    if data.accuracy > WORST_ACCURACY:
        refuse("location_unsure")
    away = distance_m(s.latitude, s.longitude, data.latitude, data.longitude)
    if away - data.accuracy > s.radius_m:
        refuse("too_far_from_site", away)

    local = now.astimezone(TIMEZONE)
    day, at = local.date(), local.time().replace(second=0, microsecond=0)
    last = db.scalar(select(GateScan).where(GateScan.employee_id == e.id, GateScan.accepted.is_(True))
                     .order_by(GateScan.at.desc()).limit(1))
    a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.day == day))
    if last is not None and now - last.at < AGAIN_AFTER:
        return {"direction": last.direction, "time": _hhmm(last.at), "site": s.name, "repeated": True}
    note = f"Gate: {s.name}"[:200]
    status = arrival_status(db.get(Business, person.org_id), at)
    if a is None:
        a = Attendance(org_id=person.org_id, employee_id=e.id, day=day, status=status, check_in=at, note=note,
                       user_name=e.full_name[:120])
        db.add(a)
        direction = "in"
    elif a.check_in is None:
        a.check_in, a.status, a.note, a.user_name = at, status, note, e.full_name[:120]
        direction = "in"
    else:
        a.check_out, a.user_name = at, e.full_name[:120]
        direction = "out"
    db.add(GateScan(org_id=person.org_id, site_id=s.id, employee_id=e.id, at=now, direction=direction, accepted=True,
                    distance_m=round(away), accuracy_m=round(data.accuracy)))
    db.commit()
    return {"direction": direction, "time": at.strftime("%H:%M"), "site": s.name, "repeated": False, "status": a.status,
            "check_in": a.check_in.strftime("%H:%M") if a.check_in else None,
            "check_out": a.check_out.strftime("%H:%M") if a.check_out else None}


def arrival_status(b: Business | None, at) -> str:
    """'late' after the working day's start plus the minutes allowed, else 'present'."""
    if b is None or b.work_starts is None:
        return "present"
    limit = datetime.combine(datetime.min, b.work_starts) + timedelta(minutes=b.late_after_minutes or 0)
    return "late" if datetime.combine(datetime.min, at) > limit else "present"


class RulesIn(BaseModel):
    work_starts: time
    late_after_minutes: int = Field(ge=0, le=240)


@router.get("/attendance-rules")
def attendance_rules(person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    return {"work_starts": b.work_starts.strftime("%H:%M"), "late_after_minutes": b.late_after_minutes}


@router.put("/attendance-rules")
def save_attendance_rules(data: RulesIn, person: Person = Depends(manager), db: Session = Depends(tenant_db)):
    b = db.get(Business, person.org_id)
    b.work_starts, b.late_after_minutes = data.work_starts.replace(second=0, microsecond=0), data.late_after_minutes
    db.commit()
    return attendance_rules(person, db)


def _hhmm(moment: datetime) -> str:
    return moment.astimezone(TIMEZONE).strftime("%H:%M")
