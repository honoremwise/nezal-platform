"""Departments: code, cost centre, the department above, its head (who leads everyone below), the detail page and
the journal split by cost centre."""

from .conftest import approve_payroll, client_for
from .test_hr import hire


def test_department_details_tree_and_head(kasha):
    c = client_for(kasha)
    ops = c.post("/api/departments", json={"name": "Operations", "code": "ops", "cost_centre": "CC-100", "location": "Kigali"}).json()
    assert (ops["code"], ops["cost_centre"], ops["location"]) == ("OPS", "CC-100", "Kigali")
    assert c.post("/api/departments", json={"name": "Store", "code": "OPS"}).json()["detail"]["code"] == "code_taken"
    kitchen = c.post("/api/departments", json={"name": "Kitchen", "parent_id": ops["id"]}).json()
    assert kitchen["parent"] == "Operations"
    loop = c.patch(f"/api/departments/{ops['id']}", json={"name": "Operations", "parent_id": kitchen["id"]})
    assert loop.json()["detail"]["code"] == "parent_loop"

    boss = hire(c, "Diane", "Uwera", email="diane@kasha.rw", department_id=ops["id"])
    cook = hire(c, "Jean", "Habimana", department_id=kitchen["id"])
    hire(c, "Paul", "Other")
    set_head = c.patch(f"/api/departments/{ops['id']}", json={"name": "Operations", "head_id": boss["id"]}).json()
    assert set_head["head"] == "Diane Uwera" and set_head["cost_centre"] == "CC-100"
    # Turning off sends only the name: the other details stay.
    off = c.patch(f"/api/departments/{ops['id']}", json={"name": "Operations", "is_active": False}).json()
    assert (off["is_active"], off["head"], off["code"]) == (False, "Diane Uwera", "OPS")
    c.patch(f"/api/departments/{ops['id']}", json={"name": "Operations", "is_active": True})

    # The head leads everyone in the department and the departments below it.
    team = client_for(kasha, role="member", email="diane@kasha.rw").get("/api/me/team").json()
    assert [t["name"] for t in team] == ["Jean Habimana"]

    c.post(f"/api/employees/{cook['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 300_000})
    detail = c.get(f"/api/departments/{kitchen['id']}").json()
    assert [p["name"] for p in detail["people"]] == ["Jean Habimana"]
    assert detail["monthly_cost"] == [{"currency": "RWF", "amount": 300_000, "decimals": 0}]
    top = c.get(f"/api/departments/{ops['id']}").json()
    assert [k["name"] for k in top["children"]] == ["Kitchen"] and top["people"][0]["is_head"] is True


def test_journal_by_cost_centre(kasha):
    c = client_for(kasha)
    ops = c.post("/api/departments", json={"name": "Operations", "cost_centre": "CC-100"}).json()
    kitchen = c.post("/api/departments", json={"name": "Kitchen", "parent_id": ops["id"]}).json()
    sales = c.post("/api/departments", json={"name": "Sales", "cost_centre": "CC-200"}).json()
    for first, dept, pay in (("Jean", kitchen, 300_000), ("Aline", sales, 400_000)):
        e = hire(c, first, "Test", department_id=dept["id"])
        c.post(f"/api/employees/{e['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": pay})
    run = c.post("/api/payroll/runs", json={"month": "2026-09"}).json()
    approve_payroll(kasha, run['id'])
    lines = c.get(f"/api/payroll/runs/{run['id']}/journal.csv").text.splitlines()
    assert lines[0].endswith("cost_centre")
    salaries = [line for line in lines if "Salaries and wages" in line]
    assert [line.split(",")[-1] for line in salaries] == ["CC-100", "CC-200"]
    assert [line.split(",")[3] for line in salaries] == ["300000", "400000"]
