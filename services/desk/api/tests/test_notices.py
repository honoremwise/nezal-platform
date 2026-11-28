"""The bell: a notice for each reply, assignment, approval and deadline, even with emails turned off."""

from .test_tickets import AGENT, LEAD, STAFF, setup


def test_the_bell(kasha, outbox):
    c, it, staff, agent, t = setup(kasha)
    mine = agent.get("/api/notifications").json()
    assert mine["unread"] == 1 and mine["items"][0]["kind"] == "ticket_new"
    assert mine["items"][0]["title"] == "New request: Laptop will not start"
    assert mine["items"][0]["link"] == f"/tickets/{t['id']}"
    requester = staff.get("/api/notifications").json()
    assert requester["items"][0]["link"] == f"/requests/{t['id']}"

    # The company turns emails off: the bell still rings.
    settings = c.get("/api/settings").json()
    assert c.put("/api/settings", json={**settings, "emails_enabled": False}).status_code == 200
    outbox.clear()
    agent.post(f"/api/tickets/{t['id']}/messages", json={"body": "Hold the power button for 10 seconds."})
    assert outbox == []
    got = staff.get("/api/notifications").json()
    assert got["unread"] == 2 and got["items"][0]["kind"] == "reply_to_requester"
    assert got["items"][0]["body"].startswith("Eric Mugisha wrote")

    # Read one, then all; nobody reads someone else's.
    first = got["items"][0]["id"]
    assert agent.post(f"/api/notifications/{first}/read").status_code == 404
    staff.post(f"/api/notifications/{first}/read")
    assert staff.get("/api/notifications").json()["unread"] == 1
    staff.post("/api/notifications/read-all")
    assert staff.get("/api/notifications").json()["unread"] == 0
    assert agent.get("/api/notifications").json()["unread"] == 1
    assert LEAD and STAFF and AGENT
