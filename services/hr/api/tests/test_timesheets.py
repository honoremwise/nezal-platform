"""People paid by the hour: hours from attendance (less the unpaid break), corrected with a note, submitted,
approved by someone else, then paid by payroll with overtime above the weekly hours."""

from datetime import timedelta

from app.routes.api import today
from app.routes.timesheets import clocked, monday, split

from .conftest import client_for
from .test_hr import hire


class Mark:
    def __init__(self, status, check_in=None, check_out=None):
        from datetime import time
        self.status = status
        self.check_in = time.fromisoformat(check_in) if check_in else None
        self.check_out = time.fromisoformat(check_out) if check_out else None


def test_a_day_and_a_week_of_hours():
    assert clocked(Mark("present", "08:00", "17:30"), 60) == 510  # the break comes off a long day
    assert clocked(Mark("present", "08:00", "12:00"), 60) == 240  # not off a short one
    assert clocked(Mark("present", "08:00"), 60) is None  # no check-out: the person gives the hours
    assert clocked(Mark("absent"), 60) == 0 and clocked(None, 60) == 0
    days = [{"day": f"2026-11-{16 + i}", "minutes": m} for i, m in enumerate([600, 600, 600, 600, 600])]
    assert split(days, 45 * 60)[-1] == ("2026-11-20", 300, 300)  # past 45 hours, the rest is overtime


def test_hours_are_approved_then_paid(kasha):
    c = client_for(kasha)
    e = hire(c, "Eric", "Mugisha", email="eric@kasha.rw")
    made = c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "casual", "start_date": "2024-01-15", "pay_basis": "hourly",
                                                               "hourly_rate": 2_000, "hours_per_week": 45})
    assert made.status_code == 201, made.text
    me = client_for(kasha, role="member", email="eric@kasha.rw")

    first = (today().replace(day=1) - timedelta(days=1)).replace(day=1)  # last month
    week = monday(first) + timedelta(days=7)  # a whole week inside last month
    for i in range(5):
        day = week + timedelta(days=i)
        saved = c.put("/api/attendance", json={"day": day.isoformat(), "rows": [
            {"employee_id": e["id"], "status": "present", "check_in": "08:00", "check_out": "17:30"}]})
        assert saved.status_code == 200, saved.text
    c.put("/api/attendance", json={"day": (week + timedelta(days=5)).isoformat(), "rows": [
        {"employee_id": e["id"], "status": "present", "check_in": "08:00", "check_out": "12:00"}]})

    sheet = me.get("/api/me/timesheet", params={"week": week.isoformat()}).json()
    limit = sheet["weekly_limit"]
    assert sheet["hourly"] and sheet["status"] == "open" and sheet["total"] == 5 * 510 + 240
    assert sheet["overtime"] == max(0, 5 * 510 + 240 - limit)

    # A correction needs a note.
    saturday = (week + timedelta(days=5)).isoformat()
    assert me.put(f"/api/me/timesheet/{week}", json={"days": [{"day": saturday, "minutes": 300}]}
                  ).json()["detail"]["code"] == "note_required"
    fixed = me.put(f"/api/me/timesheet/{week}", json={"days": [{"day": saturday, "minutes": 300, "note": "Stocktake until 13:00"}]}).json()
    total = 5 * 510 + 300
    assert fixed["total"] == total and next(d for d in fixed["days"] if d["day"] == saturday)["note"] == "Stocktake until 13:00"

    sent = me.post(f"/api/me/timesheet/{week}/submit", json={"days": [{"day": saturday, "minutes": 300, "note": "Stocktake until 13:00"}]})
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "submitted"
    assert me.put(f"/api/me/timesheet/{week}", json={"days": []}).json()["detail"]["code"] == "timesheet_submitted"

    # Not by themselves; HR sends it back once, then approves.
    sheet_id = sent.json()["id"]
    assert me.post(f"/api/timesheets/{sheet_id}/approve").status_code == 403
    listed = c.get("/api/timesheets", params={"week": week.isoformat()}).json()
    assert listed["waiting"] == 1 and listed["rows"][0]["can_approve"]
    back = c.post(f"/api/timesheets/{sheet_id}/reject", json={"note": "Saturday was not agreed"}).json()
    assert (back["status"], back["sent_back"]) == ("open", "Saturday was not agreed")
    me.post(f"/api/me/timesheet/{week}/submit", json={"days": [{"day": saturday, "minutes": 300, "note": "Agreed with Aline"}]})

    # Before approval, payroll lists the weeks still waiting instead of guessing.
    run = c.post("/api/payroll/runs", json={"month": first.strftime("%Y-%m")}).json()
    assert [w["name"] for w in run["hours_waiting"]] == ["Eric Mugisha"] and week.isoformat() in run["hours_waiting"][0]["weeks"]
    assert run["slips"][0]["regular_hours"] == 0

    approved = c.post(f"/api/timesheets/{sheet_id}/approve").json()
    assert approved["status"] == "approved" and approved["approved_by"]
    run = c.post(f"/api/payroll/runs/{run['id']}/refresh").json()
    slip = run["slips"][0]
    regular, overtime = min(total, limit), max(0, total - limit)
    assert slip["regular_hours"] == round(regular * 100 / 60) / 100
    assert slip["overtime_hours"] == round(overtime * 100 / 60) / 100
    assert slip["basic"] == round(2_000 * round(regular * 100 / 60) / 100)
    assert week.isoformat() not in next(w for w in run["hours_waiting"] if w["name"] == "Eric Mugisha")["weeks"]


def test_clocking_in_and_out(kasha):
    c = client_for(kasha)
    e = hire(c, "Eric", "Mugisha", email="eric@kasha.rw")
    c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "casual", "start_date": "2024-01-15", "pay_basis": "hourly",
                                                       "hourly_rate": 2_000, "hours_per_week": 45})
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    assert me.post("/api/me/clock", json={"action": "out"}).json()["detail"]["code"] == "clock_in_first"
    came = me.post("/api/me/clock", json={"action": "in"}).json()
    assert came["check_in"] and came["check_out"] is None
    assert me.post("/api/me/clock", json={"action": "in"}).json()["detail"]["code"] == "already_clocked_in"
    left = me.post("/api/me/clock", json={"action": "out"}).json()
    assert left["check_out"]
    assert me.get("/api/me/clock").json()["hourly"] is True


def test_clocking_and_leave_made_offline(kasha):
    """A phone without internet sends clockings later with the time they were pressed (not older than 3 days),
    and a leave request with its own id, so sending it twice records it once."""
    import uuid
    from datetime import date, datetime

    from app.routes.api import TIMEZONE

    c = client_for(kasha)
    e = hire(c, "Eric", "Mugisha", email="eric@kasha.rw")
    c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "casual", "start_date": "2024-01-15", "pay_basis": "hourly",
                                                       "hourly_rate": 2_000, "hours_per_week": 45})
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    now = datetime.now(TIMEZONE)
    pressed = (now - timedelta(minutes=40)).replace(second=0, microsecond=0)
    for _ in range(2):  # sent again after a lost answer
        came = me.post("/api/me/clock", json={"action": "in", "at": pressed.isoformat()})
        assert came.status_code == 200, came.text
    if pressed.date() == now.date():
        assert came.json()["check_in"] == pressed.strftime("%H:%M")
    old = me.post("/api/me/clock", json={"action": "out", "at": (now - timedelta(days=4)).isoformat()})
    assert old.json()["detail"]["code"] == "clock_too_old"
    later = me.post("/api/me/clock", json={"action": "out", "at": (now + timedelta(hours=2)).isoformat()})
    assert later.json()["detail"]["field"] == "at"

    from .test_hr import monday_after

    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18})
    annual = next(t for t in c.get("/api/leave/types").json() if t["is_annual"])
    start = monday_after(date(today().year + 1, 3, 1))
    asked = str(uuid.uuid4())
    body = {"id": asked, "leave_type_id": annual["id"], "start_date": str(start), "end_date": str(start + timedelta(days=1))}
    first, again = me.post("/api/leave/requests", json=body), me.post("/api/leave/requests", json=body)
    assert first.status_code == again.status_code == 201 and first.json()["id"] == again.json()["id"] == asked
    assert sum(1 for r in me.get("/api/leave/requests", params={"status": "all"}).json() if r["id"] == asked) == 1
