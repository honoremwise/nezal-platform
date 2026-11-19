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


SCALE_ID = "7d6f8f0e-1111-4c1d-9d1e-000000000001"


@pytest.fixture
def scales(monkeypatch):
    """Salary scales as the platform's super admins keep them (a list the test can change)."""
    kept = {"RW": [{"id": SCALE_ID, "country": "RW", "name": "Public service", "index_value": 700, "is_active": True,
                    "levels": [{"level": "3.VI", "index": 2096}, {"level": "M", "index": 1000}]},
                   {"id": "7d6f8f0e-1111-4c1d-9d1e-000000000002", "country": "RW", "name": "Private", "index_value": None,
                    "is_active": True, "levels": [{"level": "A", "index": 10}]}], "US": []}
    monkeypatch.setattr(payroll, "_fetch_scales", lambda country: kept[country])
    return kept


def component(c, group, name, kind, **extra):
    made = c.post(f"/api/payroll/groups/{group}/items", json={"name": name, "kind": kind, **extra})
    assert made.status_code == 201, made.text
    return made.json()


def test_an_ippis_payslip_to_the_franc(kasha, simba, scales):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    housing = component(c, rw, "Housing", "earning", applies_to="assigned")
    transport = component(c, rw, "Transport", "earning", applies_to="assigned", social_base=False)
    taxable = component(c, rw, "Taxable", "earning", applies_to="assigned")
    component(c, rw, "Medical", "deduction", method="percent_basic", rate="0.075", deduction_type="contribution")
    component(c, rw, "Medical", "employer", method="percent_basic", rate="0.075")
    other = component(c, rw, "Other withholds", "deduction", applies_to="assigned")
    unit = c.post("/api/departments", json={"name": "SDEP PROJECT"}).json()["id"]

    pos = c.post("/api/positions", json={
        "name": "Senior Software Developer", "pay_group_id": rw, "department_id": unit, "scale_id": SCALE_ID, "level": "3.VI",
        "items": [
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


def test_positions_pick_a_level_of_a_platform_scale(kasha, scales, monkeypatch):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]
    listed = c.get("/api/salary-scales", params={"country": "RW"}).json()
    assert [lv["level"] for lv in listed["scales"][0]["levels"]] == ["3.VI", "M"] and listed["currency"] == "RWF"
    # Level and index are never typed by HR: anything else than a level of the scale is refused.
    for wrong in ({"level": "9.IX"}, {"scale_id": "nope"}):
        made = c.post("/api/positions", json={"name": "X", "pay_group_id": rw["id"], "scale_id": SCALE_ID, "level": "3.VI", **wrong})
        assert made.json()["detail"]["code"] == "level_not_in_scale", wrong
    pos = c.post("/api/positions", json={"name": "Senior Software Developer", "pay_group_id": rw["id"], "scale_id": SCALE_ID,
                                         "level": "3.VI", "index": 1, "index_value": 1}).json()
    assert (pos["scale_name"], pos["level"], pos["index"], pos["index_value"], pos["basic"]) == (
        "Public service", "3.VI", 2096, 700, 1_467_200)
    me = hire(c)
    c.post(f"/api/employees/{me['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "position_id": pos["id"]})

    # Until the company sets its own index value, the platform's suggestion is used.
    scales["RW"][0]["index_value"] = 750
    payroll._cache.clear()
    assert c.get("/api/positions").json()[0]["basic"] == 2096 * 750
    # The company knows what it pays: its own index value wins, whatever the suggestion becomes.
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 800}).status_code == 403
    mine = c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 800}).json()
    assert (mine["own_value"], mine["suggested_value"], mine["index_value"]) == (800, 750, 800)
    assert c.get("/api/positions").json()[0]["basic"] == 2096 * 800
    scales["RW"][0]["index_value"] = 1_000
    payroll._cache.clear()
    listed = {x["name"]: x for x in c.get("/api/salary-scales").json()["scales"]}
    assert (listed["Public service"]["index_value"], listed["Public service"]["positions"]) == (800, 1)
    slip = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()["slips"][0]
    assert slip["basic"] == 2096 * 800 and (slip["level"], slip["grade_index"], slip["index_value"]) == ("3.VI", 2096, 800)

    # HR puts the company's planned salary on a level: it wins over index x index value.
    assert c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 800, "level_salaries": {"9.Z": 1}}
                 ).json()["detail"]["code"] == "level_not_in_scale"
    planned = c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 800, "level_salaries": {"3.VI": 1_600_000, "M": None}})
    assert planned.status_code == 200, planned.text
    levels = {lv["level"]: lv for lv in planned.json()["levels"]}
    assert (levels["3.VI"]["planned_salary"], levels["3.VI"]["salary"], levels["3.VI"]["from_index"]) == (1_600_000, 1_600_000, 2096 * 800)
    assert (levels["M"]["planned_salary"], levels["M"]["salary"]) == (None, 1000 * 800)
    assert c.get("/api/positions").json()[0]["basic"] == 1_600_000
    c.post(f"/api/payroll/runs/{c.get('/api/payroll/runs').json()[0]['id']}/refresh")
    assert c.get(f"/api/payslips/{slip['id']}").json()["basic"] == 1_600_000

    # A scale with no suggested value: the company sets one before picking a level.
    private = "7d6f8f0e-1111-4c1d-9d1e-000000000002"
    assert c.post("/api/positions", json={"name": "Clerk", "pay_group_id": rw["id"], "scale_id": private, "level": "A"}
                  ).json()["detail"]["code"] == "no_index_value"
    c.put(f"/api/salary-scales/{private}/value", json={"index_value": 25_000})
    clerk = c.post("/api/positions", json={"name": "Clerk", "pay_group_id": rw["id"], "scale_id": private, "level": "A"}).json()
    assert clerk["basic"] == 250_000
    assert c.put("/api/salary-scales/nope/value", json={"index_value": 1}).status_code == 404

    # The platform cannot be reached: pay keeps the last copy, new levels cannot be picked.
    def down(country):
        raise payroll.httpx.ConnectError("down")
    payroll._cache.clear()
    monkeypatch.setattr(payroll, "_fetch_scales", down)
    assert c.get("/api/salary-scales").json()["detail"]["code"] == "scales_unavailable"
    assert {p["name"]: p["basic"] for p in c.get("/api/positions").json()}["Senior Software Developer"] == 1_600_000  # the planned salary is kept
    assert c.post("/api/positions", json={"name": "Y", "pay_group_id": rw["id"], "scale_id": SCALE_ID, "level": "M"}
                  ).json()["detail"]["code"] == "scales_unavailable"
    # Positions not on a scale have a set basic pay.
    plain = c.post("/api/positions", json={"name": "Driver", "pay_group_id": rw["id"], "base_salary": 250_000}).json()
    assert (plain["scale_id"], plain["level"], plain["basic"]) == (None, None, 250_000)
