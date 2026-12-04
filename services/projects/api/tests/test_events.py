"""People given this application in the Nezal account can be added to work before their first visit, and are no
longer offered once their access is gone; the company's name follows the Nezal account."""

import uuid

from app import events

from .conftest import client_for


def access(business, email, apps, name="Eric Mugisha"):
    return events.handle({"id": str(uuid.uuid4()), "kind": "identity.access.changed", "org_id": str(business.id),
                          "data": {"user_id": str(uuid.uuid4()), "email": email, "name": name, "applications": apps}})


def test_people_follow_their_access(kasha):
    c = client_for(kasha)  # the business exists here once someone has opened the application
    assert access(kasha, "Eric@Kasha.rw", ["projects", "hr"])
    assert "eric@kasha.rw" in [p["email"] for p in c.get("/api/people").json()]
    access(kasha, "eric@kasha.rw", ["hr"])  # projects taken away
    assert "eric@kasha.rw" not in [p["email"] for p in c.get("/api/people").json()]
    access(kasha, "nobody@kasha.rw", ["hr"])  # never had it: not added
    assert "nobody@kasha.rw" not in [p["email"] for p in c.get("/api/people").json()]


def test_the_company_name_follows_the_account(kasha):
    c = client_for(kasha)
    events.handle({"id": str(uuid.uuid4()), "kind": "identity.company.changed", "org_id": str(kasha.id),
                   "data": {"name": "Kasha Rwanda Ltd"}})
    from app.db import tenant_session
    from app.models import Business

    with tenant_session(kasha.id) as db:
        assert db.get(Business, kasha.id).name == "Kasha Rwanda Ltd"
    assert c.get("/api/people").status_code == 200
