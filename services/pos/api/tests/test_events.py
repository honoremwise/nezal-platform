"""Events with the other Nezal applications: closed shifts go to HR; people whose POS access was taken away in
their Nezal account are refused at once."""

import uuid

from sqlalchemy import select

from app import auth, events
from app.db import tenant_session
from app.models import OutboxEvent

from .test_sales import till  # noqa: F401  (till is a fixture)


def access(org_id, user_id, applications, event_id=None):
    return {"id": str(event_id or uuid.uuid4()), "kind": "identity.access.changed", "org_id": str(org_id),
            "data": {"user_id": str(user_id), "applications": applications}}


def test_a_closed_shift_is_told_to_hr(till, kasha):
    c = till["c"]
    assert c.post(f"/api/shifts/{till['shift']['id']}/close", json={"counted_cash": 10000}).status_code == 200
    with tenant_session("") as db:
        rows = db.scalars(select(OutboxEvent).where(OutboxEvent.org_id == kasha.id)).all()
    assert [r.kind for r in rows] == ["pos.shift.closed"]
    data = rows[0].payload
    assert data["email"] == "aline@example.rw" and data["shift_id"] == till["shift"]["id"]
    assert data["opened_at"] < data["closed_at"] and data["branch"]


def test_someone_whose_access_was_taken_away_is_refused_at_once(till, kasha):
    c = till["c"]
    me = auth.unpack_session(c.cookies[auth.SESSION_COOKIE])
    assert c.get("/api/branches").status_code == 200
    removed = access(kasha.id, me.user_id, ["hr"])
    assert events.handle(removed) is True and events.handle(removed) is False  # once
    refused = c.get("/api/branches")
    assert refused.status_code == 401 and refused.json()["detail"]["code"] == "access_removed"
    events.handle(access(kasha.id, me.user_id, ["hr", "pos"]))  # given back
    assert c.get("/api/branches").status_code == 200
    # A business that never opened POS: nothing is kept.
    assert events.handle(access(uuid.uuid4(), me.user_id, [])) is True
