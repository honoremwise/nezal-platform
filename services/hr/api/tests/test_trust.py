"""Trust: HR roles, the change history, the access log, two people for money."""

from datetime import timedelta

from app import notify
from app.routes.api import today

from .conftest import client_for
from .test_hr import hire


def test_roles_limit_what_each_person_reaches(kasha):
    owner = client_for(kasha)
    sales = owner.post("/api/departments", json={"name": "Sales"}).json()
    eric = hire(owner, email="eric@kasha.rw", department_id=sales["id"])
    owner.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 400_000})
    head = hire(owner, "Diane", "Uwera", email="diane@kasha.rw")
    for email, role in (("pay@kasha.rw", "payroll"), ("hr@kasha.rw", "hr"), ("audit@kasha.rw", "auditor")):
        assert owner.post("/api/hr-roles", json={"email": email, "role": role}).status_code == 201
    assert owner.post("/api/hr-roles", json={"email": "diane@kasha.rw", "role": "department_head"}).json()["detail"]["code"] == "required"
    owner.post("/api/hr-roles", json={"email": "diane@kasha.rw", "role": "department_head", "department_ids": [sales["id"]]})
    assert owner.post("/api/hr-roles", json={"email": "aline@example.rw", "role": "auditor"}).json()["detail"]["code"] == "not_yourself"

    pay = client_for(kasha, role="member", email="pay@kasha.rw")
    hr = client_for(kasha, role="member", email="hr@kasha.rw")
    audit = client_for(kasha, role="member", email="audit@kasha.rw")
    assert hr.get("/api/me").json()["hr_role"] == "hr" and "pay" not in hr.get("/api/me").json()["permissions"]

    # HR officers: people yes, pay no (not even reading it).
    assert hr.get(f"/api/employees/{eric['id']}").json()["contract"]["gross_salary"] is None
    assert hr.get(f"/api/employees/{eric['id']}/contracts").json()["detail"]["code"] == "no_pay_access"
    assert hr.get("/api/payroll/runs").status_code == 403
    assert hr.patch(f"/api/employees/{eric['id']}", json={**owner.get(f"/api/employees/{eric['id']}").json(), "job_title": "Seller",
                                                          "pay_group_id": None}).status_code == 200
    assert hr.post("/api/hr-roles", json={"email": "x@kasha.rw", "role": "admin"}).json()["detail"]["code"] == "admins_only"
    # Payroll officers: pay yes, changing people no.
    assert pay.get(f"/api/employees/{eric['id']}").json()["contract"]["gross_salary"] == 400_000
    assert pay.post("/api/payroll/runs", json={"month": "2026-10"}).status_code == 201
    assert pay.post("/api/departments", json={"name": "X"}).json()["detail"]["code"] == "no_people_access"
    # Auditors read everything, change nothing.
    assert audit.get("/api/payroll/runs").status_code == 200
    assert audit.post("/api/departments", json={"name": "Y"}).json()["detail"]["code"] == "read_only"
    # A department head leads their department: they see the team and decide its leave.
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    assert [p["name"] for p in diane.get("/api/me/team").json()] == ["Seller Mugisha"] or [p["name"] for p in diane.get("/api/me/team").json()] == ["Eric Mugisha"]
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    annual = next(t for t in owner.get("/api/leave/types").json() if t["is_annual"])
    start = today() + timedelta(days=20)
    while start.weekday() > 4:
        start += timedelta(days=1)
    asked = me.post("/api/leave/requests", json={"leave_type_id": annual["id"], "start_date": str(start), "end_date": str(start)}).json()
    assert [r["id"] for r in diane.get("/api/leave/requests").json()] == [asked["id"]]
    assert diane.post(f"/api/leave/requests/{asked['id']}/approve", json={}).json()["status"] == "approved"
    assert head["id"]


def test_change_history_access_log_and_two_people_for_money(kasha):
    owner = client_for(kasha)
    owner.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "hr_email": "hr@kasha.rw",
                                     "two_person_payroll": True})
    eric = hire(owner, email="eric@kasha.rw", bank_name="BK", bank_account="000123456")
    owner.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 400_000})
    other = client_for(kasha, role="admin", email="boss@kasha.rw")

    # Payment details: a change waits for a second person, and the employee is told.
    notify.OUTBOX.clear()
    record = owner.get(f"/api/employees/{eric['id']}").json()
    changed = owner.patch(f"/api/employees/{eric['id']}", json={**record, "bank_account": "999988887777", "pay_group_id": None}).json()
    assert changed["bank_account"] == "000123456" and changed["pending_payment"]["bank_account"] == "999988887777"
    assert "eric@kasha.rw" in [m["To"] for m in notify.OUTBOX]
    assert owner.post(f"/api/employees/{eric['id']}/payment-details/confirm").json()["detail"]["code"] == "confirm_other_person"
    done = other.post(f"/api/employees/{eric['id']}/payment-details/confirm").json()
    assert done["bank_account"] == "999988887777" and done["pending_payment"] is None

    # Payroll: who prepared it does not approve it.
    run = owner.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    assert owner.post(f"/api/payroll/runs/{run['id']}/approve").json()["detail"]["code"] == "approve_other_person"
    step1 = other.post(f"/api/payroll/runs/{run['id']}/approve").json()  # the HR manager's step
    assert (step1["status"], step1["waiting_for"], step1["can_approve"]) == ("draft", "owner", False)
    assert other.post(f"/api/payroll/runs/{run['id']}/approve").json()["detail"]["code"] == "approved_one_step"
    ceo = client_for(kasha, role="owner", email="ceo@kasha.rw")
    assert ceo.post(f"/api/payroll/runs/{run['id']}/approve").json()["status"] == "approved"

    # The change history says who changed what; masked where it is sensitive.
    history = owner.get("/api/change-log", params={"employee_id": eric["id"]}).json()
    bank = next(h for h in history if h["entity"] == "employee" and "bank_account" in h["changes"])
    assert bank["changes"]["bank_account"] == ["•••••3456", "••••••••7777"] and bank["user_email"] == "boss@kasha.rw"
    assert any(h["entity"] == "payroll" and h["changes"].get("status") == ["draft", "approved"] for h in owner.get("/api/change-log").json())
    # Who looked at Eric's record.
    other.get(f"/api/employees/{eric['id']}")
    seen = owner.get("/api/access-log", params={"employee_id": eric["id"]}).json()
    assert {a["user_email"] for a in seen} >= {"boss@kasha.rw"}
    assert client_for(kasha, role="member", email="eric@kasha.rw").get("/api/change-log").status_code == 403
