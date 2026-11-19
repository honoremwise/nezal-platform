"""Email notices (leave, training, reviews, goals) and the daily reminders, each sent once."""

from datetime import timedelta

import pytest

from app import notify, reminders
from app.routes.api import today

from .conftest import client_for
from .test_hr import hire


@pytest.fixture(autouse=True)
def empty_outbox():
    notify.OUTBOX.clear()
    yield
    notify.OUTBOX.clear()


def sent() -> list[tuple[str, str]]:
    return [(m["To"], m["Subject"]) for m in notify.OUTBOX]


def test_leave_emails_go_to_the_manager_hr_and_back(kasha):
    c = client_for(kasha)
    saved = c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "hr_email": "HR@Kasha.rw"}).json()
    assert saved["hr_email"] == "HR@kasha.rw" and saved["emails_enabled"]
    assert c.put("/api/settings", json={"work_days": [1], "annual_leave_days": 18, "hr_email": "nope"}).status_code == 422
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    annual = next(t for t in c.get("/api/leave/types").json() if t["is_annual"])
    start = today() + timedelta(days=14)
    while start.weekday() > 4:
        start += timedelta(days=1)
    asked = me.post("/api/leave/requests", json={"leave_type_id": annual["id"], "start_date": str(start), "end_date": str(start)})
    assert asked.status_code == 201, asked.text
    assert sorted(to for to, _ in sent()) == ["HR@kasha.rw", "diane@kasha.rw"]
    assert "Eric Mugisha" in notify.OUTBOX[0]["Subject"] and "/leave" in notify.OUTBOX[0].get_content()
    notify.OUTBOX.clear()
    c.post(f"/api/leave/requests/{asked.json()['id']}/approve", json={})
    assert sent() == [("eric@kasha.rw", "Your leave was approved")]
    assert {e["kind"] for e in c.get("/api/emails").json()} == {"leave_asked", "leave_decided"}
    assert me.get("/api/emails").status_code == 403


def test_training_reviews_goals_and_reminders_once(kasha):
    c = client_for(kasha)
    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "hr_email": "hr@kasha.rw"})
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    eric = hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    due = today() + timedelta(days=7)
    c.post("/api/courses", json={"name": "Fire safety", "mandatory": True, "audience": "everyone", "due_date": str(due)})
    assert sorted(to for to, s in sent() if s == "New training: Fire safety") == ["diane@kasha.rw", "eric@kasha.rw"]
    c.get("/api/courses")  # listing again sends nothing new
    assert len(sent()) == 2

    notify.OUTBOX.clear()
    assert reminders.run_for(str(kasha.id), today()) == 2  # due in 7 days, for both
    assert all(s.startswith("Reminder: Fire safety") for _, s in sent())
    assert reminders.run_for(str(kasha.id), today()) == 0  # never twice
    assert str(kasha.id) in reminders.business_ids()

    notify.OUTBOX.clear()
    c.post("/api/reviews/cycles", json={"name": "2026", "questions": ["What went well?"], "due_date": str(today() + timedelta(days=2))})
    assert sorted(to for to, s in sent() if s.startswith("Your review is open")) == ["diane@kasha.rw", "eric@kasha.rw"]
    notify.OUTBOX.clear()
    reminders.run_for(str(kasha.id), today())
    review_mails = sorted(to for to, s in sent() if "review" in s.lower())
    assert "eric@kasha.rw" in review_mails and "diane@kasha.rw" in review_mails and "hr@kasha.rw" in review_mails

    notify.OUTBOX.clear()
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    goal = c.post(f"/api/employees/{eric['id']}/goals", json={"title": "Open 20 accounts"}).json()
    diane.put(f"/api/goals/{goal['id']}/evaluation", json={"rating": 4, "evaluation": "Well done"})
    assert sent() == [("eric@kasha.rw", "Your goal was evaluated: Open 20 accounts")]

    notify.OUTBOX.clear()
    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "emails_enabled": False})
    c.post("/api/courses", json={"name": "Hygiene", "audience": "everyone"})
    assert sent() == []


def test_whos_out_calendar(kasha):
    c = client_for(kasha)
    hire(c, email="eric@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    other = client_for(kasha, role="member", email="someone@kasha.rw")
    sick = next(t for t in c.get("/api/leave/types").json() if t["name"].lower().startswith("sick"))
    start = today() + timedelta(days=10)
    while start.weekday() > 4:
        start += timedelta(days=1)
    asked = me.post("/api/leave/requests", json={"leave_type_id": sick["id"], "start_date": str(start), "end_date": str(start)})
    window = {"start": str(start - timedelta(days=3)), "end": str(start + timedelta(days=3))}
    assert [a["status"] for a in c.get("/api/leave/calendar", params=window).json()["away"]] == ["pending"]
    assert other.get("/api/leave/calendar", params=window).json()["away"] == []  # not decided yet
    c.post(f"/api/leave/requests/{asked.json()['id']}/approve", json={})
    seen = other.get("/api/leave/calendar", params=window).json()["away"][0]
    assert (seen["employee"], seen["leave_type"]) == ("Eric Mugisha", None)  # the kind of leave stays private
    assert me.get("/api/leave/calendar", params=window).json()["away"][0]["leave_type"].startswith("Sick")
    assert c.get("/api/leave/calendar", params={"start": "2026-01-01", "end": "2026-12-31"}).status_code == 422
