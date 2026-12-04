"""An employee's name, contacts and payment details are shared with the other applications when they change."""

from sqlalchemy import select

from app.db import tenant_session
from app.models import OutboxEvent

from .conftest import client_for
from .test_hr import hire


def told(org_id, employee_id):
    with tenant_session(org_id) as db:
        return [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.kind == "hr.employee.changed").order_by(OutboxEvent.created_at))
                if e.payload["employee_id"] == employee_id]


def test_a_new_employee_and_a_change_are_shared(kasha):
    c = client_for(kasha)
    eric = hire(c, email="Eric@Kasha.rw", phone="+250 788 000 111")
    sent = told(kasha.id, eric["id"])
    assert sent and sent[-1]["name"] == "Eric Mugisha" and sent[-1]["email"] == "eric@kasha.rw" and sent[-1]["active"]
    before = len(sent)
    assert c.patch(f"/api/employees/{eric['id']}", json={"first_name": "Eric", "last_name": "Mugisha", "hire_date": "2024-01-15", "email": "eric@kasha.rw", "phone": "+250 788 999 999"}).status_code == 200
    after = told(kasha.id, eric["id"])
    assert len(after) == before + 1 and after[-1]["phone"] == "+250 788 999 999"
