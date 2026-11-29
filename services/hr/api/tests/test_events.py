"""Events with the other Nezal applications: a leaver is announced; a closed POS shift counts as a day worked."""

import uuid
from datetime import date

from sqlalchemy import select

from app import events
from app.db import tenant_session
from app.models import Attendance, OutboxEvent

from .conftest import client_for
from .test_hr import hire


def sent(org_id, kind):
    with tenant_session("") as db:
        return [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.org_id == org_id,
                                                                         OutboxEvent.kind == kind))]


def shift(org_id, email, opened="2030-03-04T05:58:00+00:00", closed="2030-03-04T15:05:00+00:00", event_id=None):
    return {"id": str(event_id or uuid.uuid4()), "kind": "pos.shift.closed", "org_id": str(org_id),
            "data": {"email": email, "branch": "Kimironko", "opened_at": opened, "closed_at": closed}}


def test_a_leaver_is_announced_with_the_change(kasha):
    c = client_for(kasha)
    e = hire(c, email="Cashier@Example.rw")
    assert c.post(f"/api/employees/{e['id']}/left", json={"left_on": "2030-02-28"}).status_code == 200
    assert sent(kasha.id, "hr.employee.left") == [{"employee_id": e["id"], "email": "cashier@example.rw",
                                                   "left_on": "2030-02-28"}]
    # Refused changes announce nothing.
    assert c.post(f"/api/employees/{e['id']}/left", json={"left_on": "2030-02-28"}).status_code == 409
    assert len(sent(kasha.id, "hr.employee.left")) == 1


def test_a_closed_pos_shift_counts_as_a_day_worked_once(kasha):
    c = client_for(kasha)
    e = hire(c, email="cashier@example.rw")
    first = shift(kasha.id, "CASHIER@example.rw")
    assert events.handle(first) is True
    assert events.handle(first) is False  # the same event again: ignored
    with tenant_session(kasha.id) as db:
        day = db.scalar(select(Attendance).where(Attendance.employee_id == uuid.UUID(e["id"])))
        assert (day.day, day.status, day.check_in.isoformat(), day.check_out.isoformat()) == \
            (date(2030, 3, 4), "present", "07:58:00", "17:05:00")  # Kigali time
        assert day.note == "POS shift at Kimironko"
    # A later, shorter shift that day only widens the times when it starts earlier or ends later.
    events.handle(shift(kasha.id, "cashier@example.rw", opened="2030-03-04T05:30:00+00:00",
                        closed="2030-03-04T09:00:00+00:00"))
    with tenant_session(kasha.id) as db:
        day = db.scalar(select(Attendance).where(Attendance.employee_id == uuid.UUID(e["id"])))
        assert (day.check_in.isoformat(), day.check_out.isoformat()) == ("07:30:00", "17:05:00")
    # Nobody with that email, or another business: nothing happens.
    events.handle(shift(kasha.id, "stranger@example.rw"))
    with tenant_session(kasha.id) as db:
        assert len(db.scalars(select(Attendance)).all()) == 1
