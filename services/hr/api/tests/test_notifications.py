"""The bell: the same notices as the emails (even with emails off), HR's notices for everyone handling HR, and
announcements for everybody."""

from datetime import timedelta

from app import notify
from app.routes.api import today

from .conftest import client_for
from .test_hr import hire


def test_bell_for_approvals_decisions_and_announcements(kasha):
    notify.OUTBOX.clear()
    c = client_for(kasha)
    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "emails_enabled": False})  # no email at all: the bell still works
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    annual = next(t for t in c.get("/api/leave/types").json() if t["is_annual"])
    start = today() + timedelta(days=14)
    while start.weekday() > 4:
        start += timedelta(days=1)
    asked = me.post("/api/leave/requests", json={"leave_type_id": annual["id"], "start_date": str(start), "end_date": str(start)}).json()
    assert notify.OUTBOX == []

    bell = diane.get("/api/notifications").json()
    assert bell["unread"] == 1 and bell["items"][0]["link"] == "/leave" and "Eric" in bell["items"][0]["title"]
    assert "http" not in bell["items"][0]["body"]
    hr_bell = c.get("/api/notifications").json()  # the owner handles HR: sees HR's copy
    assert hr_bell["unread"] == 1 and hr_bell["items"][0]["for_hr"]
    assert me.get("/api/notifications").json()["unread"] == 0

    diane.post(f"/api/notifications/{bell['items'][0]['id']}/read")
    assert diane.get("/api/notifications").json()["unread"] == 0
    assert c.get("/api/notifications").json()["unread"] == 1  # HR's copy is read by each person on their own

    c.post(f"/api/leave/requests/{asked['id']}/approve", json={})
    mine = me.get("/api/notifications").json()
    assert mine["unread"] == 1 and "approved" in mine["items"][0]["title"].lower()

    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "emails_enabled": True})
    notify.OUTBOX.clear()
    c.post("/api/announcements", json={"title": "Office closed Friday", "body": "Public holiday.", "pinned": False})
    assert sorted(m["To"] for m in notify.OUTBOX) == ["diane@kasha.rw", "eric@kasha.rw"]
    assert me.get("/api/notifications").json()["items"][0]["title"] == "Announcement: Office closed Friday"
    c.post("/api/announcements", json={"title": "Bell only", "body": "No email.", "email": False})
    assert len(notify.OUTBOX) == 2 and me.get("/api/notifications").json()["unread"] == 3
    me.post("/api/notifications/read-all")
    assert me.get("/api/notifications").json()["unread"] == 0
