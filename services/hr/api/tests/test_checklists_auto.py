"""Joining and leaving checklists start by themselves, tell who has tasks, and are checked before first and final pay."""

import pytest
from sqlalchemy import select

from app.db import tenant_session
from app.models import Notification

from .conftest import client_for
from .test_hr import hire
from .test_payroll import months_back

pytestmark = pytest.mark.auto_checklists


def bell(org_id, kind):
    with tenant_session(org_id) as db:
        return [(n.recipient, n.title) for n in db.scalars(select(Notification).where(Notification.kind == kind))]


def test_joining_tasks_start_by_themselves_and_people_are_told(kasha):
    c = client_for(kasha)
    joining = next(x for x in c.get("/api/checklists").json() if x["kind"] == "onboarding")
    assert joining["automatic"] is True
    eric = hire(c, email="eric@kasha.rw")
    tasks = c.get(f"/api/employees/{eric['id']}/tasks").json()
    assert len(tasks) == len(joining["items"]) and all(t["checklist_id"] == joining["id"] for t in tasks)
    assert c.get(f"/api/employees/{eric['id']}").json()["checklists"]["onboarding"]["done"] == 0
    told = bell(kasha.id, "tasks.onboarding")
    assert any(r == "role:hr" for r, _ in told) and any(r == "eric@kasha.rw" for r, _ in told)
    # Starting it again by hand gives the same tasks, not new ones.
    again = c.post(f"/api/employees/{eric['id']}/checklists", json={"checklist_id": joining["id"]})
    assert sorted(t["id"] for t in again.json()) == sorted(t["id"] for t in tasks)
    assert len(c.get(f"/api/employees/{eric['id']}/tasks").json()) == len(tasks)

    # A checklist that does not start by itself.
    c.put(f"/api/checklists/{joining['id']}", json={**joining, "automatic": False})
    aline = hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    assert c.get(f"/api/employees/{aline['id']}/tasks").json() == []


def test_leaving_tasks_start_when_someone_leaves(kasha):
    c = client_for(kasha)
    leaving = next(x for x in c.get("/api/checklists").json() if x["kind"] == "offboarding")
    eric = hire(c, email="eric@kasha.rw")
    assert c.post(f"/api/employees/{eric['id']}/left", json={"left_on": "2030-02-28"}).status_code == 200
    tasks = [t for t in c.get(f"/api/employees/{eric['id']}/tasks").json() if t["kind"] == "offboarding"]
    assert len(tasks) == len(leaving["items"])
    progress = c.get(f"/api/employees/{eric['id']}").json()["checklists"]
    assert progress["offboarding"] == {"done": 0, "total": len(tasks), "overdue": progress["offboarding"]["overdue"]}


def test_first_pay_waits_for_the_joining_tasks_or_a_reason(kasha):
    c = client_for(kasha)
    month = months_back(1)
    eric = hire(c, email="eric@kasha.rw", hire_date=str(month), national_id="1199080012345123", bank_name="BK",
                bank_account="000123")
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": str(month),
                                                           "gross_salary": 500_000, "job_title": "Cashier"})
    run = c.post("/api/payroll/runs", json={"month": month.strftime("%Y-%m")}).json()
    shown = c.get(f"/api/payroll/runs/{run['id']}").json()["checklists_open"]
    assert [(p["name"], p["pay"]) for p in shown] == [("Eric Mugisha", "first")] and shown[0]["tasks"]

    hr = client_for(kasha, role="admin", email="hr-approver@example.rw")
    refused = hr.post(f"/api/payroll/runs/{run['id']}/approve")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "checklists_open"
    assert refused.json()["detail"]["people"][0]["name"] == "Eric Mugisha"

    # Done: nothing in the way.
    for t in c.get(f"/api/employees/{eric['id']}/tasks").json():
        c.post(f"/api/tasks/{t['id']}/done")
    assert c.get(f"/api/payroll/runs/{run['id']}").json()["checklists_open"] == []
    assert hr.post(f"/api/payroll/runs/{run['id']}/approve").status_code == 200
