"""Consultants: outside payroll, paid each month with Rwanda's withholding tax on service fees kept back unless
they file their own declarations; approved by others than whoever made the payment; the tax report and reminder."""

from datetime import date, timedelta

from app import reminders
from app.routes.api import today
from app.routes.consultants import wht_due

from .conftest import client_for
from .test_hr import hire


def last_month() -> str:
    return (today().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def test_consultants_are_paid_outside_payroll_with_withholding_tax(kasha):
    c = client_for(kasha)
    staff = hire(c, "Eric", "Mugisha")
    c.post(f"/api/employees/{staff['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    advisor = hire(c, "Jean", "Habimana", tin="123456789")
    made = c.post(f"/api/employees/{advisor['id']}/contracts", json={"kind": "consultant", "start_date": "2024-01-15",
                                                                     "job_title": "IT consultant", "gross_salary": 1_000_000})
    assert made.status_code == 201, made.text
    month = last_month()

    # Payroll leaves the consultant out (and does not count them as missing a contract).
    run = c.post("/api/payroll/runs", json={"month": month}).json()
    assert [s["employee"] for s in run["slips"]] == ["Eric Mugisha"] and run["without_contract"] == []
    # Staff on payroll are not consultants.
    assert c.post("/api/consultant-payments", json={"employee_id": staff["id"], "month": month, "description": "x",
                                                    "amount": 1}).json()["detail"]["code"] == "not_a_consultant"

    listed = c.get("/api/consultants").json()
    assert [(x["name"], x["fee"], x["rate"], x["declares_tax"]) for x in listed] == [("Jean Habimana", 1_000_000, "0.15", False)]
    assert c.get("/api/consultant-payments", params={"month": month}).json()["not_paid_yet"][0]["name"] == "Jean Habimana"

    # Not declaring: 15% kept back.
    pay = c.post("/api/consultant-payments", json={"employee_id": advisor["id"], "month": month,
                                                   "description": "Network audit", "amount": 1_000_000})
    assert pay.status_code == 201, pay.text
    p = pay.json()
    assert (p["withheld"], p["net"], p["status"], p["waiting_for"], p["tin"]) == (150_000, 850_000, "draft", "hr", "123456789")
    assert p["prepared_by_me"] and not p["can_approve"]

    # Whoever made it does not approve it; HR manager, then CEO.
    assert c.post(f"/api/consultant-payments/{p['id']}/approve").json()["detail"]["code"] == "approve_other_person"
    hr = client_for(kasha, role="admin", email="hr-approver@example.rw")
    ceo = client_for(kasha, role="owner", email="ceo@example.rw")
    member = client_for(kasha, role="member", email="eric@kasha.rw")
    assert member.post(f"/api/consultant-payments/{p['id']}/approve").status_code == 403
    back = hr.post(f"/api/consultant-payments/{p['id']}/reject", json={"note": "Wrong amount"}).json()
    assert back["sent_back"] == "Wrong amount" and back["approvals"] == []

    # The consultant shows they file their own declarations: paid in full, the draft follows.
    assert c.put(f"/api/employees/{advisor['id']}/tax-status", json={"declares_tax": True}).status_code == 200
    redone = c.get("/api/consultant-payments", params={"month": month}).json()["payments"][0]
    assert (redone["withheld"], redone["net"], redone["declares_tax"]) == (0, 1_000_000, True)
    c.put(f"/api/employees/{advisor['id']}/tax-status", json={"declares_tax": False})
    changed = c.put(f"/api/consultant-payments/{p['id']}", json={"description": "Network audit", "amount": 1_200_000}).json()
    assert (changed["withheld"], changed["net"], changed["sent_back"]) == (180_000, 1_020_000, None)

    assert c.post(f"/api/consultant-payments/{p['id']}/paid", json={}).json()["detail"]["code"] == "approve_first"
    first = hr.post(f"/api/consultant-payments/{p['id']}/approve").json()
    assert first["waiting_for"] == "owner" and first["status"] == "draft"
    assert hr.post(f"/api/consultant-payments/{p['id']}/approve").json()["detail"]["code"] == "approved_one_step"
    done = ceo.post(f"/api/consultant-payments/{p['id']}/approve").json()
    assert done["status"] == "approved" and [a["step"] for a in done["approvals"]] == ["hr", "owner"]
    assert c.put(f"/api/consultant-payments/{p['id']}", json={"description": "x", "amount": 1}).json()["detail"]["code"] == "payment_approved"
    assert c.delete(f"/api/consultant-payments/{p['id']}").status_code == 409

    # Paid on the 1st of this month: this month's withholding tax report, due on the 15th of next month.
    paid_on = today().replace(day=1)
    paid = c.post(f"/api/consultant-payments/{p['id']}/paid", json={"paid_on": paid_on.isoformat()}).json()
    assert paid["status"] == "paid"
    report = c.get("/api/consultant-payments/withholding", params={"month": paid_on.strftime("%Y-%m")}).json()
    assert [(r["employee"], r["tin"], r["amount"], r["withheld"]) for r in report["rows"]] == [("Jean Habimana", "123456789", 1_200_000, 180_000)]
    assert report["totals"] == [{"currency": "RWF", "amount": 1_200_000, "withheld": 180_000, "net": 1_020_000}]
    assert report["due_by"] == wht_due(paid_on).isoformat()
    csv = c.get("/api/consultant-payments/withholding.csv", params={"month": paid_on.strftime("%Y-%m")})
    assert csv.status_code == 200 and "123456789" in csv.text and "180000" in csv.text

    # The month after: a reminder to declare and pay it (once).
    next_month = (paid_on + timedelta(days=32)).replace(day=6)
    reminders.run_for(str(kasha.id), next_month)
    reminders.run_for(str(kasha.id), next_month)
    titles = [n["title"] for n in c.get("/api/notifications").json()["items"] if n["title"].startswith("Withholding tax")]
    assert titles == [f"Withholding tax to pay by {wht_due(paid_on):%d %B}: 180,000 RWF"]
    assert c.get("/api/employees/" + advisor["id"]).json()["declares_tax"] is False


def test_withholding_tax_is_due_15_days_after_the_month():
    assert wht_due(date(2026, 10, 1)) == date(2026, 11, 15)
    assert wht_due(date(2026, 2, 1)) == date(2026, 3, 15)
