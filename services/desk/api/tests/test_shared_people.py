"""People from Nezal HR are beneficiaries here, kept up to date; suppliers kept here are shared with Nezal Finance."""

import uuid

from sqlalchemy import select

from app import events
from app.db import tenant_session
from app.models import OutboxEvent

from .conftest import client_for


def employee(business, employee_id, **data):
    return events.handle({"id": str(uuid.uuid4()), "kind": "hr.employee.changed", "org_id": str(business.id),
                          "data": {"employee_id": employee_id, "name": "Eric Mugisha", "email": "eric@kasha.rw", "phone": None,
                                   "tin": None, "bank_name": "Bank of Kigali", "bank_account": "00040-1", "momo_number": None,
                                   "active": True, **data}})


def test_employees_become_beneficiaries(kasha):
    c = client_for(kasha)
    eric = str(uuid.uuid4())
    assert employee(kasha, eric)
    found = [s for s in c.get("/api/suppliers").json() if s["name"] == "Eric Mugisha"]
    assert len(found) == 1 and found[0]["kind"] == "beneficiary" and found[0]["account_number"] == "00040-1"
    employee(kasha, eric, name="Eric M. Mugisha", bank_account="00040-2")
    found = [s for s in c.get("/api/suppliers").json() if "Mugisha" in s["name"]]
    assert len(found) == 1 and found[0]["name"] == "Eric M. Mugisha" and found[0]["account_number"] == "00040-2"
    employee(kasha, eric, active=False)
    assert all(s["is_active"] is False for s in c.get("/api/suppliers", params={"everyone": True}).json() if "Mugisha" in s["name"])


def test_suppliers_are_shared(kasha):
    c = client_for(kasha)
    made = c.post("/api/suppliers", json={"name": "Kigali Office Supplies", "bank_name": "Bank of Kigali", "account_number": "0004"})
    assert made.status_code in (200, 201), made.text
    with tenant_session(kasha.id) as db:
        sent = [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.kind == "desk.supplier.changed"))
                if e.payload["supplier_id"] == made.json()["id"]]
    assert sent and sent[-1]["pay_to"] == "Bank of Kigali 0004"


def test_sources_of_funds_and_budgets_are_shared_with_finance(kasha):
    c = client_for(kasha)
    main = c.post("/api/funding-accounts", json={"name": "Main account", "budget": 1_000_000}).json()
    with tenant_session(kasha.id) as db:
        sent = [e.payload for e in db.scalars(select(OutboxEvent).where(OutboxEvent.kind == "desk.fund.changed"))
                if e.payload["fund_id"] == main["id"]]
    assert sent and sent[-1]["budget"] == 1_000_000 and sent[-1]["spent"] == 0 and sent[-1]["name"] == "Main account"
    # The budget changed in Nezal Finance comes back here.
    assert events.handle({"id": str(uuid.uuid4()), "kind": "finance.fund_budget.changed", "org_id": str(kasha.id),
                          "data": {"fund_id": main["id"], "budget": 1_500_000, "year": main["budget_year"], "by": "books@kasha.rw"}})
    again = {a["id"]: a for a in c.get("/api/funding-accounts").json()}[main["id"]]
    assert again["budget"] == 1_500_000 and again["left"] == 1_500_000
