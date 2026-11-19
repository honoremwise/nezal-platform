"""Pay changes with approval steps, applied as a new contract; pay history."""

from datetime import timedelta

from app import notify
from app.routes.api import today

from .conftest import client_for
from .test_hr import hire


def contract(c, e, salary=400_000, start="2024-01-15"):
    made = c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "permanent", "start_date": start, "gross_salary": salary,
                                                               "job_title": "Cashier"})
    assert made.status_code == 201, made.text


def test_a_raise_asked_by_the_manager_approved_by_hr_then_paid(kasha):
    c = client_for(kasha)
    c.put("/api/settings", json={"work_days": [1, 2, 3, 4, 5], "annual_leave_days": 18, "hr_email": "hr@kasha.rw"})
    assert c.get("/api/settings/pay-change-steps").json()["steps"] == ["manager", "hr"]
    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw")
    eric = hire(c, manager_id=boss["id"], email="eric@kasha.rw")
    contract(c, eric)
    diane = client_for(kasha, role="member", email="diane@kasha.rw")
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    when = today() + timedelta(days=10)
    assert me.post("/api/pay-changes", json={"employee_id": eric["id"], "effective_date": str(when), "new_salary": 9}).status_code == 404

    notify.OUTBOX.clear()
    asked = diane.post("/api/pay-changes", json={"employee_id": eric["id"], "reason": "merit", "effective_date": str(when),
                                                 "new_salary": 450_000, "note": "Best seller of the year"})
    assert asked.status_code == 201, asked.text
    ch = asked.json()
    # Diane is his manager: her step counts; HR is next.
    assert (ch["step"], ch["waiting_for"], ch["change_percent"], ch["status"]) == (0, "hr", 12.5, "pending")
    assert [m["To"] for m in notify.OUTBOX] == ["hr@kasha.rw"]
    assert diane.post(f"/api/pay-changes/{ch['id']}/approve", json={}).json()["detail"]["code"] == "approve_other_person"
    assert diane.post("/api/pay-changes", json={"employee_id": eric["id"], "effective_date": str(when), "new_salary": 1}
                      ).json()["detail"]["code"] == "pay_change_pending"
    assert [x["can_decide"] for x in c.get("/api/pay-changes", params={"status": "pending"}).json()] == [True]

    done = c.post(f"/api/pay-changes/{ch['id']}/approve", json={"note": "OK"}).json()
    assert done["status"] == "approved" and [d["step"] for d in done["decisions"]] == ["manager", "hr"]
    contracts = c.get(f"/api/employees/{eric['id']}/contracts").json()
    assert (contracts[0]["gross_salary"], contracts[0]["start_date"]) == (450_000, str(when))
    assert contracts[1]["end_date"] == str(when - timedelta(days=1))
    history = me.get(f"/api/employees/{eric['id']}/pay-history").json()
    assert [(h["pay"], h["change_percent"], h["reason"]) for h in history["history"]] == [(450_000, 12.5, "merit"), (400_000, None, None)]
    assert history["pending"] == []
    other = hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    assert me.get(f"/api/employees/{other['id']}/pay-history").status_code == 404


def test_steps_owner_only_and_rejection(kasha):
    c = client_for(kasha)  # the owner
    hr = client_for(kasha, role="admin", email="hr@kasha.rw")
    assert c.put("/api/settings/pay-change-steps", json={"steps": ["owner", "hr"]}).json()["steps"] == ["hr", "owner"]
    eric = hire(c, email="eric@kasha.rw")  # no line manager: that step would be skipped
    contract(c, eric)
    ch = hr.post("/api/pay-changes", json={"employee_id": eric["id"], "effective_date": str(today() + timedelta(days=5)),
                                           "new_salary": 500_000, "reason": "promotion", "new_title": "Supervisor"}).json()
    assert (ch["waiting_for"], ch["step"]) == ("hr", 0)  # HR asked: someone else does the HR step
    assert hr.post(f"/api/pay-changes/{ch['id']}/approve", json={}).json()["detail"]["code"] == "approve_other_person"
    no = c.post(f"/api/pay-changes/{ch['id']}/reject", json={"note": "Next year"}).json()
    assert no["status"] == "rejected" and no["decisions"][-1]["note"] == "Next year"
    assert len(c.get(f"/api/employees/{eric['id']}/contracts").json()) == 1
    # The owner asks: their own step counts as their say, but HR (another person) still has to approve.
    yes = c.post("/api/pay-changes", json={"employee_id": eric["id"], "effective_date": str(today() + timedelta(days=5)),
                                           "new_salary": 480_000, "reason": "promotion", "new_title": "Supervisor"}).json()
    assert (yes["status"], yes["waiting_for"]) == ("pending", "hr")
    assert c.post(f"/api/pay-changes/{yes['id']}/approve", json={}).json()["detail"]["code"] == "approve_other_person"
    yes = hr.post(f"/api/pay-changes/{yes['id']}/approve", json={}).json()
    assert yes["status"] == "approved" and c.get(f"/api/employees/{eric['id']}").json()["job_title"] == "Supervisor"
