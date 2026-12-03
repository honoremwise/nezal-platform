"""Timesheets for people paid by the hour.

Each day's hours come from attendance: check-out less check-in, less the company's unpaid break on days of
5 hours or more. People clock in and out themselves (or HR marks the day sheet). Each week (Monday to Sunday)
the person checks their days, corrects a day with a note where the clock is wrong or missing, and submits it;
their manager (anyone above them in the reporting lines) or HR approves it or sends it back. Whoever submitted
a week does not approve it.

Payroll pays approved hours. Hours above the pay group's weekly hours in a week are overtime (paid at the pay
group's overtime rate when the person is eligible for overtime). Weeks not approved yet are listed on the draft
payroll instead of being guessed.
"""

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Person, current_person
from ..models import Attendance, Business, Employee, Timesheet, utcnow
from .api import TIMEZONE, clean, my_employee, problem, tenant_db, today, who
from .employees import current_contract

router = APIRouter(prefix="/api")

LONG_DAY = 5 * 60  # a day of this many minutes or more has the unpaid break taken off


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def parse_week(text: str | None) -> date:
    try:
        return monday(date.fromisoformat(text)) if text else monday(today())
    except ValueError:
        raise problem(422, "invalid", "week") from None


def is_hourly(db: Session, e: Employee, day: date | None = None) -> bool:
    c = current_contract(db, e.id, day) if day else current_contract(db, e.id)
    return c is not None and c.pay_basis == "hourly" and c.kind != "consultant"


def weekly_limit(db: Session, e: Employee) -> int:
    from .payroll import group_of

    g = group_of(db, e)
    return (g.weekly_hours if g else 45) * 60


def clocked(a: Attendance | None, break_minutes: int) -> int | None:
    """Minutes worked on a day from its attendance: None when the day has a check-in but no check-out."""
    if a is None or a.status in ("absent", "off"):
        return 0
    if a.check_in is None and a.check_out is None:
        return 0
    if a.check_in is None or a.check_out is None:
        return None
    minutes = (a.check_out.hour * 60 + a.check_out.minute) - (a.check_in.hour * 60 + a.check_in.minute)
    if minutes >= LONG_DAY:
        minutes -= break_minutes
    return max(minutes, 0)


def split(days: list[dict], limit: int) -> list[tuple[str, int, int]]:
    """Each day's (day, regular, overtime) minutes: once the week passes its limit, the rest is overtime."""
    out, total = [], 0
    for d in sorted(days, key=lambda x: x["day"]):
        m = d.get("minutes") or 0
        regular = max(0, min(m, limit - total))
        out.append((d["day"], regular, m - regular))
        total += m
    return out


def build(db: Session, e: Employee, week: date, sheet: Timesheet | None) -> list[dict]:
    """The week's days: the clock from attendance, and the person's own figure where they corrected it."""
    b = db.get(Business, e.org_id)
    marks = {a.day: a for a in db.scalars(select(Attendance).where(
        Attendance.employee_id == e.id, Attendance.day >= week, Attendance.day <= week + timedelta(days=6)))}
    saved = {d["day"]: d for d in (sheet.days if sheet else [])}
    days = []
    for i in range(7):
        day = week + timedelta(days=i)
        clock = clocked(marks.get(day), b.break_minutes)
        own = saved.get(day.isoformat())
        a = marks.get(day)
        corrected = own is not None and own.get("note") and own.get("minutes") != clock
        days.append({"day": day.isoformat(), "check_in": a.check_in.strftime("%H:%M") if a and a.check_in else None,
                     "check_out": a.check_out.strftime("%H:%M") if a and a.check_out else None, "clock": clock,
                     "minutes": own["minutes"] if corrected else clock, "note": own.get("note") if corrected else None,
                     "employed": e.hire_date <= day and (e.left_on is None or day <= e.left_on)})
    return days


def work_out(sheet: Timesheet, days: list[dict], limit: int) -> None:
    sheet.days = [{"day": d["day"], "clock": d["clock"], "minutes": d["minutes"], "note": d["note"]} for d in days]
    parts = split(sheet.days, limit)
    sheet.total_minutes = sum(r + o for _, r, o in parts)
    sheet.regular_minutes = sum(r for _, r, _ in parts)
    sheet.overtime_minutes = sum(o for _, _, o in parts)
    sheet.weekly_limit = limit


def sheet_out(db: Session, e: Employee, week: date, sheet: Timesheet | None, person: Person | None = None) -> dict:
    limit = sheet.weekly_limit if sheet and sheet.status == "approved" else weekly_limit(db, e)
    days = build(db, e, week, sheet)
    if sheet is not None and sheet.status == "approved":  # what was approved, whatever the clock says since
        kept = {d["day"]: d for d in sheet.days}
        for d in days:
            d["clock"], d["minutes"], d["note"] = kept[d["day"]]["clock"], kept[d["day"]]["minutes"], kept[d["day"]]["note"]
    parts = {day: (r, o) for day, r, o in split(days, limit)}
    for d in days:
        d["regular"], d["overtime"] = parts[d["day"]]
    missing = [d["day"] for d in days if d["minutes"] is None and d["employed"]]
    out = {"id": str(sheet.id) if sheet else None, "employee_id": str(e.id), "employee": e.full_name, "code": e.code,
           "week_start": week.isoformat(), "status": sheet.status if sheet else "open", "days": days,
           "total": sum((d["minutes"] or 0) for d in days), "regular": sum(d["regular"] for d in days),
           "overtime": sum(d["overtime"] for d in days), "weekly_limit": limit, "missing": missing,
           "sent_back": sheet.sent_back if sheet else None, "approved_by": sheet.approved_by if sheet else None,
           "submitted_at": sheet.submitted_at.isoformat() if sheet and sheet.submitted_at else None,
           "break_minutes": db.get(Business, e.org_id).break_minutes, "hourly": is_hourly(db, e)}
    if person is not None:
        out["can_approve"] = bool(sheet and sheet.status == "submitted" and can_approve(db, person, e))
    return out


def _sheet(db: Session, e: Employee, week: date, lock: bool = False) -> Timesheet | None:
    q = select(Timesheet).where(Timesheet.employee_id == e.id, Timesheet.week_start == week)
    return db.scalar(q.with_for_update() if lock else q)


def _me(db: Session, person: Person) -> Employee:
    e = my_employee(db, person)
    if e is None:
        raise problem(404, "no_employee_record")
    return e


def can_approve(db: Session, person: Person, e: Employee) -> bool:
    from .growth import reports_of

    mine = my_employee(db, person)
    if mine is not None and mine.id == e.id:
        return False  # never your own hours
    return person.can("people") or (mine is not None and e.id in reports_of(db, mine))


# ---------- clocking in and out ----------

class ClockIn(BaseModel):
    action: str = Field(pattern="^(in|out)$")
    at: datetime | None = None  # pressed on a phone offline: the time it was pressed (sent later)


OFFLINE_CLOCK_DAYS = 3


@router.post("/me/clock")
def clock(data: ClockIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Clock in or out now (Kigali time). A second clock-in the same day is refused; clocking out again moves it."""
    e = _me(db, person)
    now = datetime.now(TIMEZONE)
    if data.at is not None:
        # Clocked without internet: the time on the phone, if it is a believable one.
        pressed = (data.at if data.at.tzinfo else data.at.replace(tzinfo=TIMEZONE)).astimezone(TIMEZONE)
        if pressed > now + timedelta(minutes=5):
            raise problem(422, "invalid", "at")
        if pressed < now - timedelta(days=OFFLINE_CLOCK_DAYS):
            raise problem(422, "clock_too_old", "at")
        now = min(pressed, now)
    day, at = now.date(), now.time().replace(second=0, microsecond=0)
    a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.day == day).with_for_update())
    sheet = _sheet(db, e, monday(day))
    if sheet is not None and sheet.status != "open":
        raise problem(409, "timesheet_submitted")
    if data.action == "in":
        if a is not None and a.check_in == at and data.at is not None:
            pass  # the same offline clock-in sent again
        elif a is not None and a.check_in is not None:
            raise problem(409, "already_clocked_in")
        if a is None:
            a = Attendance(org_id=e.org_id, employee_id=e.id, day=day, status="present")
            db.add(a)
        a.check_in, a.user_name = at, who(person)
    else:
        if a is None or a.check_in is None:
            raise problem(409, "clock_in_first")
        a.check_out, a.user_name = at, who(person)
    db.commit()
    return {"day": day.isoformat(), "check_in": a.check_in.strftime("%H:%M") if a.check_in else None,
            "check_out": a.check_out.strftime("%H:%M") if a.check_out else None}


@router.get("/me/clock")
def my_clock(person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = _me(db, person)
    a = db.scalar(select(Attendance).where(Attendance.employee_id == e.id, Attendance.day == today()))
    return {"day": today().isoformat(), "check_in": a.check_in.strftime("%H:%M") if a and a.check_in else None,
            "check_out": a.check_out.strftime("%H:%M") if a and a.check_out else None, "hourly": is_hourly(db, e)}


# ---------- my timesheet ----------

@router.get("/me/timesheet")
def my_timesheet(week: str | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = _me(db, person)
    start = parse_week(week)
    return sheet_out(db, e, start, _sheet(db, e, start))


class DayIn(BaseModel):
    day: date
    minutes: int | None = Field(default=None, ge=0, le=24 * 60)
    note: str | None = Field(default=None, max_length=200)


class SheetIn(BaseModel):
    days: list[DayIn] = Field(default_factory=list, max_length=7)


def _save(db: Session, person: Person, e: Employee, start: date, data: SheetIn) -> Timesheet:
    if start > monday(today()):
        raise problem(422, "future_day", "week")
    sheet = _sheet(db, e, start, lock=True)
    if sheet is not None and sheet.status != "open":
        raise problem(409, "timesheet_submitted")
    if sheet is None:
        sheet = Timesheet(org_id=e.org_id, employee_id=e.id, week_start=start, status="open", days=[])
        db.add(sheet)
    days = build(db, e, start, sheet)
    by_day = {d["day"]: d for d in days}
    for i, change in enumerate(data.days):
        d = by_day.get(change.day.isoformat())
        if d is None or not d["employed"] or change.day > today():
            raise problem(422, "invalid", f"days.{i}.day")
        if change.minutes != d["clock"]:
            note = clean(change.note)
            if not note:
                raise problem(422, "note_required", f"days.{i}.note")  # a correction says why
            d["minutes"], d["note"] = change.minutes, note
        else:
            d["minutes"], d["note"] = d["clock"], None
    work_out(sheet, days, weekly_limit(db, e))
    return sheet


@router.put("/me/timesheet/{week}")
def save_my_timesheet(week: str, data: SheetIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    e = _me(db, person)
    start = parse_week(week)
    sheet = _save(db, person, e, start, data)
    db.commit()
    return sheet_out(db, e, start, sheet)


@router.post("/me/timesheet/{week}/submit")
def submit_my_timesheet(week: str, data: SheetIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from .. import notify

    e = _me(db, person)
    if not is_hourly(db, e):
        raise problem(409, "not_hourly")
    start = parse_week(week)
    sheet = _save(db, person, e, start, data)
    missing = [d["day"] for d in sheet.days if d["minutes"] is None and e.hire_date.isoformat() <= d["day"] <= today().isoformat()]
    if missing:
        raise problem(422, "missing_hours", "days")  # a day with a check-in and no check-out: give its hours
    sheet.status, sheet.submitted_at, sheet.sent_back = "submitted", utcnow(), None
    b = db.get(Business, e.org_id)
    to = (e.manager.email if e.manager and e.manager.email else None) or notify.to_hr(db, e.org_id)
    notify.queue(db, e.org_id, to, f"Timesheet to approve: {e.full_name}, week of {start:%d %b}",
                 f"{e.full_name} submitted {sheet.total_minutes // 60}h{sheet.total_minutes % 60:02d} for the week of "
                 f"{start:%d %B %Y} ({sheet.overtime_minutes // 60}h{sheet.overtime_minutes % 60:02d} overtime).\n"
                 f"{notify.link(b.slug, '/timesheets?week=' + start.isoformat())}",
                 "timesheet_submitted", f"timesheet:{sheet.id}:{sheet.submitted_at.timestamp()}")
    db.commit()
    return sheet_out(db, e, start, sheet)


# ---------- approving ----------

@router.get("/timesheets")
def team_timesheets(week: str | None = None, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    """Everyone paid by the hour this person approves hours for, with their week (submitted or not)."""
    start = parse_week(week)
    end = start + timedelta(days=6)
    people = [e for e in db.scalars(select(Employee).where(Employee.org_id == person.org_id, Employee.hire_date <= end)
                                    .order_by(Employee.first_name, Employee.last_name))
              if (e.left_on is None or e.left_on >= start) and is_hourly(db, e, min(end, today())) and can_approve(db, person, e)]
    if not people and not person.can("people"):
        raise problem(403, "forbidden")
    sheets = {s.employee_id: s for s in db.scalars(select(Timesheet).where(
        Timesheet.org_id == person.org_id, Timesheet.week_start == start))}
    rows = [sheet_out(db, e, start, sheets.get(e.id), person) for e in people]
    return {"week_start": start.isoformat(), "rows": rows,
            "waiting": sum(1 for r in rows if r["status"] == "submitted")}


def _approvable(db: Session, person: Person, sheet_id: uuid.UUID) -> Timesheet:
    sheet = db.scalar(select(Timesheet).where(Timesheet.id == sheet_id, Timesheet.org_id == person.org_id).with_for_update())
    if sheet is None:
        raise problem(404, "not_found")
    if sheet.status != "submitted":
        raise problem(409, "not_submitted")
    if not can_approve(db, person, sheet.employee):
        raise problem(403, "not_your_step")
    return sheet


@router.post("/timesheets/{sheet_id}/approve")
def approve_timesheet(sheet_id: uuid.UUID, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    sheet = _approvable(db, person, sheet_id)
    e = sheet.employee
    work_out(sheet, build(db, e, sheet.week_start, sheet), weekly_limit(db, e))  # as it stands now
    sheet.status, sheet.approved_by, sheet.approved_by_id, sheet.approved_at = "approved", who(person), str(person.user_id), utcnow()
    db.commit()
    return sheet_out(db, e, sheet.week_start, sheet, person)


class BackIn(BaseModel):
    note: str = Field(min_length=1, max_length=500)


@router.post("/timesheets/{sheet_id}/reject")
def reject_timesheet(sheet_id: uuid.UUID, data: BackIn, person: Person = Depends(current_person), db: Session = Depends(tenant_db)):
    from .. import notify

    sheet = _approvable(db, person, sheet_id)
    e = sheet.employee
    sheet.status, sheet.sent_back = "open", data.note.strip()
    b = db.get(Business, e.org_id)
    if e.email:
        notify.queue(db, e.org_id, e.email, f"Timesheet sent back: week of {sheet.week_start:%d %b}",
                     f"{who(person)} sent your timesheet back.\nWhy: {sheet.sent_back}\n"
                     f"{notify.link(b.slug, '/my-timesheet?week=' + sheet.week_start.isoformat())}",
                     "timesheet_rejected", f"timesheet-back:{sheet.id}:{utcnow().timestamp()}")
    db.commit()
    return sheet_out(db, e, sheet.week_start, sheet, person)


# ---------- what payroll pays ----------

def hours_for(db: Session, e: Employee, first: date, last: date) -> tuple[bool, int, int, list[str]]:
    """For a pay period: (uses timesheets, regular minutes, overtime minutes, weeks not approved yet).
    Someone who has never had a timesheet keeps the old estimate from their contract's weekly hours."""
    if db.scalar(select(Timesheet.id).where(Timesheet.employee_id == e.id).limit(1)) is None:
        return False, 0, 0, []
    start, end = max(first, e.hire_date), min(last, e.left_on or last, today())
    regular = overtime = 0
    waiting = []
    week = monday(start)
    while week <= end:
        sheet = _sheet(db, e, week)
        if sheet is None or sheet.status != "approved":
            waiting.append(week.isoformat())
        else:
            for day, r, o in split(sheet.days, sheet.weekly_limit):
                if start.isoformat() <= day <= last.isoformat():
                    regular, overtime = regular + r, overtime + o
        week += timedelta(days=7)
    return True, regular, overtime, waiting


def waiting_in(db: Session, run) -> list[dict]:
    """People paid by the hour on a draft payroll whose weeks are not all approved."""
    out = []
    for s in run.slips:
        if s.pay_basis != "hourly":
            continue
        uses, _, _, weeks = hours_for(db, s.employee, run.period_start, run.period_end)
        if uses and weeks:
            out.append({"id": str(s.employee_id), "name": s.employee_name, "weeks": weeks})
    return out
