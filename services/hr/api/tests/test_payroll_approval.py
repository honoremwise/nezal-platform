"""Whoever makes or changes a payroll never approves it; an HR manager then the CEO approve; it is made automatically."""

from datetime import date

from app.db import tenant_session
from app.models import Business
from app.routes.payroll import auto_payroll

from .conftest import client_for
from .test_hr import hire


def staff(c):
    e = hire(c, email="eric@kasha.rw")
    c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    return e


def test_made_automatically_then_hr_manager_then_ceo(kasha):
    c = client_for(kasha)
    staff(c)
    with tenant_session(kasha.id) as db:
        b = db.get(Business, kasha.id)
        assert auto_payroll(db, b, date(2026, 10, 24)) == 0  # before the company's day (25th)
        assert auto_payroll(db, b, date(2026, 10, 25)) == 1
        db.commit()
        assert auto_payroll(db, b, date(2026, 10, 26)) == 0  # once a month
        db.commit()
    run = c.get("/api/payroll/runs").json()[0]
    assert run["month"] == "2026-10" and run["made_automatically"] and run["user_name"] == "Nezal HR (automatic)"
    assert any("Payroll to approve" in n["title"] for n in c.get("/api/notifications").json()["items"])

    ceo = c  # the owner did not make it: the system did
    member = client_for(kasha, role="member", email="eric@kasha.rw")
    assert member.post(f"/api/payroll/runs/{run['id']}/approve").status_code == 403
    assert ceo.get(f"/api/payroll/runs/{run['id']}").json()["waiting_for"] == "hr"

    admin = client_for(kasha, role="admin", email="hr-boss@kasha.rw")  # an HR manager
    # Sent back: approvals start again.
    back = admin.post(f"/api/payroll/runs/{run['id']}/reject", json={"note": "Overtime missing"}).json()
    assert back["approvals"] == [] and back["waiting_for"] == "hr"
    step1 = admin.post(f"/api/payroll/runs/{run['id']}/approve").json()
    assert step1["waiting_for"] == "owner" and [a["step"] for a in step1["approvals"]] == ["hr"]
    assert admin.post(f"/api/payroll/runs/{run['id']}/approve").json()["detail"]["code"] == "approved_one_step"
    done = ceo.post(f"/api/payroll/runs/{run['id']}/approve").json()
    assert done["status"] == "approved" and done["approved_by"] == "Aline Uwase · Aline Uwase"


def test_changing_a_payroll_starts_the_approvals_again(kasha):
    c = client_for(kasha)
    staff(c)
    admin = client_for(kasha, role="admin", email="hr-boss@kasha.rw")
    run = admin.post("/api/payroll/runs", json={"month": "2026-09"}).json()
    assert admin.post(f"/api/payroll/runs/{run['id']}/approve").json()["detail"]["code"] == "approve_other_person"
    other = client_for(kasha, role="admin", email="second@kasha.rw")
    assert other.post(f"/api/payroll/runs/{run['id']}/approve").json()["waiting_for"] == "owner"
    # The owner changes a payslip: approvals are dropped, and now the owner may not approve it.
    slip = run["slips"][0]
    c.put(f"/api/payroll/slips/{slip['id']}", json={"other_allowances": 10_000})
    again = c.get(f"/api/payroll/runs/{run['id']}").json()
    assert again["approvals"] == [] and again["prepared_by_me"] and not again["can_approve"]
    assert again["user_name"] == "Aline Uwase"  # shown as the person who last changed it


def test_payroll_settings(kasha):
    c = client_for(kasha)
    assert c.get("/api/settings/payroll").json() == {"steps": ["hr", "owner"], "auto_day": 25, "break_minutes": 60}
    assert c.put("/api/settings/payroll", json={"steps": ["owner", "payroll"], "auto_day": None}).json() == \
        {"steps": ["payroll", "owner"], "auto_day": None, "break_minutes": 60}
    assert c.put("/api/settings/payroll", json={"steps": ["hr"], "auto_day": None, "break_minutes": 30}).json()["break_minutes"] == 30
    assert c.put("/api/settings/payroll", json={"steps": ["owner"], "auto_day": 30}).status_code == 422
