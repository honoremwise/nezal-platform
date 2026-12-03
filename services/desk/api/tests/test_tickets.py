"""Agents at work: the queue, assigning, statuses, deadlines that stop while waiting, warnings and escalations,
ratings, reports, and one business never seeing another's tickets."""

from datetime import timedelta

from app import worker
from app.db import tenant_session
from app.models import Ticket, utcnow

from .conftest import client_for

AGENT = "eric@kasha.rw"
LEAD = "claude@kasha.rw"
STAFF = "olivier@kasha.rw"


def setup(kasha):
    c = client_for(kasha)
    it = next(d for d in c.get("/api/desks").json() if d["name"] == "IT support")
    c.post(f"/api/desks/{it['id']}/agents", json={"email": AGENT, "name": "Eric Mugisha"})
    c.post(f"/api/desks/{it['id']}/agents", json={"email": LEAD, "name": "Claude Iradukunda", "role": "lead"})
    staff = client_for(kasha, role="member", email=STAFF, name="Olivier Niyonzima")
    t = staff.post("/api/tickets", json={"desk_id": it["id"], "subject": "Laptop will not start", "body": "Black screen."}).json()
    return c, it, staff, client_for(kasha, role="member", email=AGENT, name="Eric Mugisha"), t


def test_the_queue_assigning_and_statuses(kasha, outbox):
    c, it, staff, agent, t = setup(kasha)
    assert t["number"] == 1 and t["status"] == "new" and t["priority"] == "normal"
    assert {m["To"] for m in outbox} == {STAFF, AGENT, LEAD}
    assert staff.get("/api/tickets").json()["detail"]["code"] == "agents_only"

    taken = agent.post(f"/api/tickets/{t['id']}/take").json()
    assert taken["assignee_email"] == AGENT
    assert agent.get("/api/tickets", params={"assignee": "me"}).json()["counts"]["mine"] == 1
    changed = agent.patch(f"/api/tickets/{t['id']}", json={"priority": "urgent", "status": "waiting"}).json()
    assert changed["priority"] == "urgent" and changed["status"] == "waiting" and changed["clock"]["stopped"]
    events = [m["body"] for m in changed["messages"] if m["kind"] == "event"]
    assert "Priority: normal → urgent." in events and "Status: new → waiting." in events
    assert agent.patch(f"/api/tickets/{t['id']}", json={"assignee_email": "nobody@kasha.rw"}).json()["detail"]["code"] == "not_an_agent"

    # The requester answers: the ticket opens again and the clock goes on.
    back = staff.post(f"/api/tickets/{t['id']}/messages", json={"body": "It is the charger, I think."}).json()
    assert back["status"] == "open" and not back["clock"]["stopped"]
    assert staff.post(f"/api/tickets/{t['id']}/rate", json={"rating": 5}).json()["detail"]["code"] == "not_resolved"
    agent.patch(f"/api/tickets/{t['id']}", json={"status": "resolved"})
    rated = staff.post(f"/api/tickets/{t['id']}/rate", json={"rating": 4, "comment": "Quick, thanks"}).json()
    assert rated["rating"] == 4
    assert agent.get("/api/tickets", params={"q": "#1", "status": "all"}).json()["tickets"][0]["id"] == t["id"]
    # Another staff member cannot read it.
    other = client_for(kasha, role="member", email="someone@kasha.rw")
    assert other.get(f"/api/tickets/{t['id']}").status_code == 404


def test_waiting_moves_the_deadlines(kasha):
    c, it, staff, agent, t = setup(kasha)
    with tenant_session(kasha.id) as db:  # it waited on the requester for two hours
        row = db.get(Ticket, __import__("uuid").UUID(t["id"]))
        before = row.resolve_by
        row.status, row.paused_at = "waiting", utcnow() - timedelta(hours=2)
        db.commit()
    staff.post(f"/api/tickets/{t['id']}/messages", json={"body": "Still broken"})
    with tenant_session(kasha.id) as db:
        row = db.get(Ticket, __import__("uuid").UUID(t["id"]))
        assert abs((row.resolve_by - before) - timedelta(hours=2)) < timedelta(seconds=5)


def test_warnings_then_escalation_once(kasha, outbox):
    c, it, staff, agent, t = setup(kasha)
    agent.post(f"/api/tickets/{t['id']}/take")
    with tenant_session(kasha.id) as db:
        row = db.get(Ticket, __import__("uuid").UUID(t["id"]))
        respond_by = row.respond_by
    outbox.clear()
    target = 8 * 60  # minutes to first answer, normal priority
    near = respond_by - timedelta(minutes=target * 0.2)
    worker.run_for(str(kasha.id), now=near)
    worker.run_for(str(kasha.id), now=near)
    assert [(m["To"], m["Subject"].split(":")[0]) for m in outbox] == [(AGENT, "[#1] Due soon")]
    outbox.clear()
    late = respond_by + timedelta(minutes=1)
    worker.run_for(str(kasha.id), now=late)
    worker.run_for(str(kasha.id), now=late)
    assert [(m["To"], m["Subject"].split(":")[0]) for m in outbox] == [(LEAD, "[#1] Late")]
    assert agent.get(f"/api/tickets/{t['id']}").json()["clock"]["respond"]["breached"] is True


def test_resolved_tickets_close_by_themselves(kasha):
    c, it, staff, agent, t = setup(kasha)
    agent.patch(f"/api/tickets/{t['id']}", json={"status": "resolved"})
    worker.run_for(str(kasha.id), now=utcnow() + timedelta(days=4))
    assert staff.get(f"/api/tickets/{t['id']}").json()["status"] == "closed"


def test_reports_for_leads_and_admins(kasha):
    c, it, staff, agent, t = setup(kasha)
    agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "Bring it to the IT office."})
    agent.patch(f"/api/tickets/{t['id']}", json={"status": "resolved"})
    staff.post(f"/api/tickets/{t['id']}/rate", json={"rating": 5})
    assert agent.get("/api/reports").json()["detail"]["code"] == "leads_only"
    lead = client_for(kasha, role="member", email=LEAD)
    r = lead.get("/api/reports").json()
    assert r["totals"]["created"] == 1 and r["totals"]["resolved"] == 1 and r["totals"]["satisfaction"] == 5.0
    assert r["totals"]["respond_met"] == 100 and r["by_desk"][0]["name"] == "IT support"
    csv = c.get("/api/reports", params={"format": "csv"})
    assert csv.status_code == 200 and "IT support" in csv.text


def test_one_business_never_sees_another(kasha, simba):
    c, it, staff, agent, t = setup(kasha)
    other = client_for(simba)
    assert other.get(f"/api/tickets/{t['id']}").status_code == 404
    assert all(d["id"] != it["id"] for d in other.get("/api/desks").json())
    assert other.get("/api/tickets").json()["tickets"] == []


def test_requests_and_replies_made_offline_are_recorded_once(kasha, outbox):
    """A phone without internet sends a new request and replies later, each with its own id: if the answer was lost
    and it is sent again, it is recorded (and announced) once."""
    import uuid

    c, it, staff, agent, _ = setup(kasha)
    made = str(uuid.uuid4())
    body = {"id": made, "desk_id": it["id"], "subject": "Printer jam", "body": "<p>Paper stuck</p>", "format": "html"}
    first, again = staff.post("/api/tickets", json=body), staff.post("/api/tickets", json=body)
    assert first.status_code == again.status_code == 201 and first.json()["id"] == again.json()["id"] == made
    assert [t["subject"] for t in staff.get("/api/my/tickets").json()].count("Printer jam") == 1
    said = str(uuid.uuid4())
    for _ in range(2):
        staff.post(f"/api/tickets/{made}/messages", json={"id": said, "body": "Still stuck.", "format": "text"})
    assert [m["body"] for m in staff.get(f"/api/tickets/{made}").json()["messages"]].count("Still stuck.") == 1
