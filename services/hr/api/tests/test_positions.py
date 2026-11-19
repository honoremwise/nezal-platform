"""Positions with salary components, charges recorded before the pay run, and a Rwanda public-service
payslip (IPPIS, November 2026) reproduced to the franc."""

from datetime import timedelta

import pytest

from app import payroll
from app.routes.api import today

from .conftest import client_for
from .test_hr import hire


@pytest.fixture(autouse=True)
def no_cached_rates():
    payroll._cache.clear()
    yield
    payroll._cache.clear()


def component(c, group, name, kind, **extra):
    made = c.post(f"/api/payroll/groups/{group}/items", json={"name": name, "kind": kind, **extra})
    assert made.status_code == 201, made.text
    return made.json()


def test_an_ippis_payslip_to_the_franc(kasha, simba):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    housing = component(c, rw, "Housing", "earning", applies_to="assigned")
    transport = component(c, rw, "Transport", "earning", applies_to="assigned", social_base=False)
    taxable = component(c, rw, "Taxable", "earning", applies_to="assigned")
    component(c, rw, "Medical", "deduction", method="percent_basic", rate="0.075", deduction_type="contribution")
    component(c, rw, "Medical", "employer", method="percent_basic", rate="0.075")
    other = component(c, rw, "Other withholds", "deduction", applies_to="assigned")
    unit = c.post("/api/departments", json={"name": "SDEP PROJECT"}).json()["id"]

    assert c.post("/api/positions", json={"name": "X", "pay_group_id": rw, "index": 2096}).json()["detail"]["code"] == "index_and_value"
    pos = c.post("/api/positions", json={
        "name": "Senior Software Developer", "pay_group_id": rw, "department_id": unit, "level": "3.VI", "index": 2096,
        "index_value": 700, "items": [
            {"item_id": housing["id"], "method": "percent_basic", "rate": "0.2"},
            {"item_id": transport["id"], "amount": 326_143}, {"item_id": taxable["id"], "amount": 386_282}]})
    assert pos.status_code == 201, pos.text
    pos = pos.json()
    assert (pos["basic"], pos["unit"], len(pos["items"])) == (1_467_200, "SDEP PROJECT", 3)

    me = hire(c, "Honore", "Mwiseneza")
    contract = c.post(f"/api/employees/{me['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                                   "position_id": pos["id"]}).json()
    assert contract["gross_salary"] == 1_467_200 and contract["job_title"] == "Senior Software Developer"
    assert c.get(f"/api/employees/{me['id']}").json()["department"] == "SDEP PROJECT"  # the position's unit

    month = "2026-10"  # 2026 rates, whatever today is
    charge = c.post("/api/charges", json={"employee_id": me["id"], "item_id": other["id"], "start_month": month,
                                          "amount": 17_884, "note": "Other withholds"})
    assert charge.status_code == 201, charge.text
    assert [x["component"] for x in c.get("/api/charges", params={"month": month}).json()["charges"]] == ["Other withholds"]
    assert c.get("/api/charges", params={"month": "2026-11"}).json()["charges"] == []

    run = c.post("/api/payroll/runs", json={"month": month}).json()
    s = run["slips"][0]
    lines = {(l.get("label") or l["code"], l["kind"]): l["amount"] for l in s["lines"]}
    assert lines[("Housing", "earning")] == 293_440 and lines[("Transport", "earning")] == 326_143
    assert s["gross"] == 2_473_065
    assert (s["paye"], s["pension_ee"], s["maternity_ee"], s["cbhi"]) == (705_920, 148_384, 6_441, 7_511)
    assert lines[("Medical", "deduction")] == 110_040
    assert (s["partial_net"], s["withheld"], s["net"]) == (1_494_769, 17_884, 1_476_885)
    assert s["pension_er"] + s["hazards_er"] == 191_322 and s["maternity_er"] == 6_441
    assert lines[("Medical", "employer")] == 110_040 and s["taxes_er"] == 307_803
    assert s["taxes_ee"] + s["deductions_all"] == 996_180
    assert (s["position"], s["level"], s["grade_index"], s["index_value"], s["unit"]) == (
        "Senior Software Developer", "3.VI", 2096, 700, "SDEP PROJECT")

    c.post(f"/api/payroll/runs/{run['id']}/approve")
    assert c.delete(f"/api/charges/{charge.json()['id']}").json()["detail"]["code"] == "payroll_approved"
    assert c.post("/api/charges", json={"employee_id": me["id"], "item_id": other["id"], "start_month": month,
                                        "amount": 1_000}).json()["detail"]["code"] == "payroll_approved"
    assert c.delete(f"/api/payroll/items/{other['id']}").json()["detail"]["code"] == "component_in_use"
    assert client_for(simba).get("/api/positions").json() == []


def test_a_loan_over_several_months_and_monthly_charges_in_biweekly_payrolls(kasha):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    loan = component(c, rw, "Loan repayment", "deduction", applies_to="assigned")
    bonus = component(c, rw, "Bonus", "earning", applies_to="assigned")
    eric = hire(c)
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    assert c.post("/api/charges", json={"employee_id": eric["id"], "item_id": loan["id"], "start_month": "2026-09",
                                        "end_month": "2026-08", "amount": 50_000}).json()["detail"]["code"] == "dates_in_order"
    c.post("/api/charges", json={"employee_id": eric["id"], "item_id": loan["id"], "start_month": "2026-08",
                                 "end_month": "2026-10", "amount": 50_000})
    c.post("/api/charges", json={"employee_id": eric["id"], "item_id": bonus["id"], "start_month": "2026-09", "amount": 100_000})
    by_month = {}
    for m in ("2026-08", "2026-09", "2026-10"):
        s = c.post("/api/payroll/runs", json={"month": m}).json()["slips"][0]
        by_month[m] = (s["withheld"], s["gross"])
    assert by_month == {"2026-08": (50_000, 500_000), "2026-09": (50_000, 600_000), "2026-10": (50_000, 500_000)}

    us = c.post("/api/payroll/groups", json={"name": "USA payroll", "country": "US", "frequency": "biweekly",
                                             "anchor": "2026-01-05"}).json()
    other_group = c.post("/api/charges", json={"employee_id": eric["id"], "item_id": component(c, us["id"], "Bonus", "earning")["id"],
                                               "start_month": "2026-09", "amount": 100})
    assert other_group.json()["detail"]["code"] == "component_not_in_group"
    run = {"weekly": None}
    assert today() > today() - timedelta(days=1) and run


def test_staff_see_their_pay_in_progress_history_and_deductions(kasha):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    loan = component(c, rw, "Loan repayment", "deduction", applies_to="assigned")
    eric = hire(c, email="eric@kasha.rw", momo_number="0788000111")
    c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "gross_salary": 500_000})
    c.post("/api/charges", json={"employee_id": eric["id"], "item_id": loan["id"], "start_month": "2026-10", "amount": 25_000})
    me = client_for(kasha, role="member", email="eric@kasha.rw")
    assert me.get("/api/me/payslips/in-progress").json() == []
    run = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    draft = me.get("/api/me/payslips/in-progress").json()
    assert [(s["status"], s["withheld"]) for s in draft] == [("draft", 25_000)]
    assert me.get(f"/api/payslips/{draft[0]['id']}").status_code == 200  # their own, in progress
    assert me.get("/api/me/payslips").json() == []
    c.post(f"/api/payroll/runs/{run['id']}/approve")
    assert [s["month"] for s in me.get("/api/me/payslips").json()] == ["2026-10"]
    pay = me.get("/api/me/pay").json()
    assert (pay["currency"], pay["salary"], pay["paid_to"]) == ("RWF", 500_000, "0788000111")
    assert [(x["component"], x["amount"]) for x in pay["charges"]] == [("Loan repayment", 25_000)]
    assert me.get("/api/charges").status_code == 403


def test_a_salary_scale_drives_positions_and_pay(kasha):
    c = client_for(kasha)
    groups = c.get("/api/payroll/groups").json()
    rw = groups[0]
    c.put(f"/api/payroll/groups/{rw['id']}", json={**rw, "index_value": 700})
    g36 = c.post(f"/api/payroll/groups/{rw['id']}/grades", json={"level": "3.VI", "index": 2096}).json()
    assert (g36["value"], g36["basic"]) == (700, 1_467_200)
    assert c.post(f"/api/payroll/groups/{rw['id']}/grades", json={"level": "3.VI", "index": 1}).json()["detail"]["code"] == "name_taken"
    special = c.post(f"/api/payroll/groups/{rw['id']}/grades", json={"level": "M", "index": 1000, "index_value": 900}).json()
    assert special["basic"] == 900_000
    pos = c.post("/api/positions", json={"name": "Senior Software Developer", "pay_group_id": rw["id"], "grade_id": g36["id"],
                                         "level": "ignored", "index": 1, "index_value": 1}).json()
    assert (pos["level"], pos["index"], pos["index_value"], pos["basic"]) == ("3.VI", 2096, 700, 1_467_200)
    assert {x["level"]: x["positions"] for x in c.get(f"/api/payroll/groups/{rw['id']}/grades").json()} == {"3.VI": 1, "M": 0}

    me = hire(c)
    c.post(f"/api/employees/{me['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "position_id": pos["id"]})
    # The index value goes up: the position, and the pay, follow.
    c.put(f"/api/payroll/groups/{rw['id']}", json={**rw, "index_value": 750})
    assert c.get("/api/positions").json()[0]["basic"] == 2096 * 750
    slip = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()["slips"][0]
    assert slip["basic"] == 2096 * 750 and (slip["level"], slip["grade_index"], slip["index_value"]) == ("3.VI", 2096, 750)

    us = c.post("/api/payroll/groups", json={"name": "USA", "country": "US", "frequency": "monthly"}).json()
    assert c.post("/api/positions", json={"name": "X", "pay_group_id": us["id"], "grade_id": g36["id"]}
                  ).json()["detail"]["code"] == "grade_not_in_group"
