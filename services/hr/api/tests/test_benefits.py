"""Benefit plans, enrolment (by HR or asked by staff), payroll deductions, and custom fields."""

from .conftest import client_for
from .test_hr import hire
from .test_positions import unit


def test_benefits_requests_and_payroll(kasha):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    eric = hire(c, email="eric@kasha.rw")
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    plan = c.post("/api/benefits/plans", json={"name": "Health insurance (family)", "pay_group_id": rw, "kind": "health",
                                               "provider": "Insurer Ltd", "employee_cost": 10_000, "employer_cost": 20_000,
                                               "dependant_cost": 5_000})
    assert plan.status_code == 201, plan.text
    plan = plan.json()
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    assert [p["name"] for p in me.get("/api/me/benefits").json()["available"]] == ["Health insurance (family)"]
    asked = me.post("/api/me/benefits", json={"plan_id": plan["id"], "start_date": "2026-10-01", "dependants": 2,
                                              "dependant_names": "Keza, Ganza"})
    assert asked.status_code == 201 and asked.json()["status"] == "requested" and asked.json()["employee_monthly"] == 20_000
    assert me.post("/api/me/benefits", json={"plan_id": plan["id"], "start_date": "2026-10-01"}).json()["detail"]["code"] == "already_enrolled"
    assert me.get("/api/me/benefits").json()["available"] == []
    approved = c.put(f"/api/benefits/enrollments/{asked.json()['id']}", json={"action": "approve"}).json()
    assert approved["status"] == "active"
    assert c.get("/api/benefits/plans").json()[0]["members"] == 1

    slip = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()["slips"][0]
    lines = {(line.get("label"), line["kind"]): line["amount"] for line in slip["lines"]}
    assert lines[("Health insurance (family)", "deduction")] == 20_000
    assert lines[("Health insurance (family)", "employer")] == 20_000
    before = c.post("/api/payroll/runs", json={"month": "2026-09"}).json()["slips"][0]
    assert all(line.get("label") != "Health insurance (family)" for line in before["lines"])  # not in the plan yet
    ended = c.put(f"/api/benefits/enrollments/{approved['id']}", json={"action": "end", "end_date": "2026-10-31"}).json()
    assert ended["end_date"] == "2026-10-31"
    assert me.get("/api/benefits/enrollments").status_code == 403


def test_custom_fields(kasha):
    c = client_for(kasha)
    eric = hire(c, email="eric@kasha.rw")
    size = c.post("/api/custom-fields", json={"label": "T-shirt size", "kind": "choice", "options": ["S", "M", "L"],
                                              "editable_by_employee": True}).json()
    blood = c.post("/api/custom-fields", json={"label": "Blood group", "kind": "text", "section": "emergency"}).json()
    secret = c.post("/api/custom-fields", json={"label": "Risk note", "visible_to_employee": False}).json()
    assert c.post("/api/custom-fields", json={"label": "Bad", "kind": "choice", "options": ["one"]}).json()["detail"]["code"] == "choice_options"
    saved = c.put(f"/api/employees/{eric['id']}/custom-fields", json={"values": {size["id"]: "M", blood["id"]: "O+", secret["id"]: "x"}})
    assert {f["label"]: f["value"] for f in saved.json()} == {"T-shirt size": "M", "Blood group": "O+", "Risk note": "x"}
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    mine = {f["label"]: f for f in me.get(f"/api/employees/{eric['id']}/custom-fields").json()}
    assert set(mine) == {"T-shirt size", "Blood group"} and mine["T-shirt size"]["can_edit"] and not mine["Blood group"]["can_edit"]
    assert me.put(f"/api/employees/{eric['id']}/custom-fields", json={"values": {size["id"]: "XL"}}).json()["detail"]["code"] == "invalid"
    assert me.put(f"/api/employees/{eric['id']}/custom-fields", json={"values": {blood["id"]: "A"}}).status_code == 403
    assert me.put(f"/api/employees/{eric['id']}/custom-fields", json={"values": {size["id"]: "L"}}).status_code == 200
    c.delete(f"/api/custom-fields/{size['id']}")
    assert "T-shirt size" not in {f["label"] for f in c.get(f"/api/employees/{eric['id']}/custom-fields").json()}


def test_a_benefit_given_to_a_position(kasha):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    us = c.post("/api/payroll/groups", json={"name": "USA", "country": "US", "frequency": "monthly"}).json()
    seller = c.post("/api/positions", json={"name": "Sales agent", "department_id": unit(c), "pay_group_id": rw, "base_salary": 300_000}).json()
    driver = c.post("/api/positions", json={"name": "Driver", "department_id": unit(c), "pay_group_id": rw, "base_salary": 250_000}).json()
    abroad = c.post("/api/positions", json={"name": "Buyer", "department_id": unit(c), "pay_group_id": us["id"], "base_salary": 300_000}).json()
    eric = hire(c, email="eric@kasha.rw")
    aline = hire(c, "Aline", "Uwase", email="aline@kasha.rw")
    for person, position in ((eric, seller), (aline, driver)):
        c.post(f"/api/employees/{person['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "position_id": position["id"]})
    bad = c.post("/api/benefits/plans", json={"name": "X", "pay_group_id": rw, "position_ids": [abroad["id"]]})
    assert bad.json()["detail"]["code"] == "position_other_group"
    airtime = c.post("/api/benefits/plans", json={"name": "Airtime", "pay_group_id": rw, "kind": "other", "employer_cost": 15_000,
                                                  "position_ids": [seller["id"]], "open_to_requests": False}).json()
    assert airtime["position_ids"] == [seller["id"]] and airtime["members"] == 1
    rows = c.get("/api/benefits/enrollments", params={"plan_id": airtime["id"]}).json()
    assert [(r["employee"], r["status"], r["position"]) for r in rows] == [("Eric Mugisha", "position", "Sales agent")]
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    assert [b["plan"] for b in me.get("/api/me/benefits").json()["mine"]] == ["Airtime"]
    run = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    lines = {s["employee"]: [(line.get("label"), line["kind"], line["amount"]) for line in s["lines"]] for s in run["slips"]}
    assert ("Airtime", "employer", 15_000) in lines["Eric Mugisha"] and all(x[0] != "Airtime" for x in lines["Aline Uwase"])
