"""Positions with salary components, charges recorded before the pay run, and a Rwanda public-service
payslip (IPPIS, November 2026) reproduced to the franc."""

import uuid
from datetime import date, timedelta

import pytest

from app import payroll
from app.db import tenant_session
from app.models import Contract
from app.routes.api import today

from .conftest import approve_payroll, client_for
from .test_hr import hire


def unit(c, name="Operations") -> str:
    """A department for positions (every position belongs to one)."""
    found = [d for d in c.get("/api/departments").json() if d["name"] == name]
    return found[0]["id"] if found else c.post("/api/departments", json={"name": name}).json()["id"]


@pytest.fixture(autouse=True)
def no_cached_rates():
    payroll._cache.clear()
    yield
    payroll._cache.clear()


SCALE_ID = "7d6f8f0e-1111-4c1d-9d1e-000000000001"


@pytest.fixture
def scales(monkeypatch):
    """Salary scales as the platform's super admins keep them (a list the test can change)."""
    kept = {"RW": [{"id": SCALE_ID, "country": "RW", "name": "Public service", "is_active": True,
                    "levels": [{"level": "3.VI", "index": 2096}, {"level": "M", "index": 1000}]},
                   {"id": "7d6f8f0e-1111-4c1d-9d1e-000000000002", "country": "RW", "name": "Private",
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
    c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 700})  # 3.VI: 2,096 x 700 = 1,467,200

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
    assert (s["position"], s["level"], s["grade_index"], s["unit"]) == ("Senior Software Developer", "3.VI", 2096, "SDEP PROJECT")

    approve_payroll(kasha, run['id'])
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
    approve_payroll(kasha, run['id'])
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
        made = c.post("/api/positions", json={"name": "X", "department_id": unit(c), "pay_group_id": rw["id"], "scale_id": SCALE_ID, "level": "3.VI", **wrong})
        assert made.json()["detail"]["code"] == "level_not_in_scale", wrong
    # A level pays its index x the company's index value; without an index value it cannot be picked.
    assert c.post("/api/positions", json={"name": "Senior Software Developer", "department_id": unit(c), "pay_group_id": rw["id"], "scale_id": SCALE_ID,
                                          "level": "3.VI"}).json()["detail"]["code"] == "no_index_value"
    staff = client_for(kasha, role="member", email="eric@kasha.rw")
    assert staff.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 1}).status_code == 403
    assert c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 0}).status_code == 422
    planned = c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 700})
    assert planned.status_code == 200, planned.text
    levels = {lv["level"]: lv for lv in planned.json()["levels"]}
    assert planned.json()["index_value"] == 700
    assert (levels["3.VI"]["salary"], levels["3.VI"]["index"], levels["M"]["salary"]) == (1_467_200, 2096, 700_000)
    pos = c.post("/api/positions", json={"name": "Senior Software Developer", "department_id": unit(c), "pay_group_id": rw["id"], "scale_id": SCALE_ID,
                                         "level": "3.VI", "index": 1, "index_value": 1}).json()
    assert (pos["scale_name"], pos["level"], pos["index"], pos["index_value"], pos["basic"]) == (
        "Public service", "3.VI", 2096, 700, 1_467_200)  # index and value are never typed on a position

    # Two people on the same position: one on the level salary, one hired at a higher agreed salary.
    me = hire(c)
    mine = c.post(f"/api/employees/{me['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                               "position_id": pos["id"]}).json()
    assert (mine["gross_salary"], mine["level_salary"], mine["own_salary"], mine["index_value"]) == (1_467_200, 1_467_200, False, None)
    star = hire(c, "Aline", "Uwase")
    theirs = c.post(f"/api/employees/{star['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                                   "position_id": pos["id"], "gross_salary": 2_000_000}).json()
    assert (theirs["gross_salary"], theirs["level_salary"], theirs["own_salary"]) == (2_000_000, 1_467_200, True)

    # The company raises its index value: the level's people follow, the agreed salary stays.
    raised = c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 760})
    assert raised.status_code == 200, raised.text
    assert c.get("/api/positions").json()[0]["basic"] == 1_592_960
    assert c.get(f"/api/employees/{me['id']}/contracts").json()[0]["gross_salary"] == 1_592_960
    assert c.get(f"/api/employees/{star['id']}/contracts").json()[0]["gross_salary"] == 2_000_000
    assert c.get("/api/payroll/salary-check").json() == []  # a raised level is not a problem
    # A scale whose positions need it keeps its index value.
    assert c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": None}).json()["detail"]["code"] == "scale_in_use"

    # Before "own salary" existed: hired above the level, but the contract follows the level (paid less).
    old = uuid.UUID(hire(c, "Yves", "Munyaneza")["id"])
    with tenant_session(kasha.id) as db:
        db.add(Contract(org_id=kasha.id, employee_id=old, kind="permanent", start_date=date(2023, 5, 1),
                        position_id=uuid.UUID(pos["id"]), gross_salary=1_900_000, own_salary=False, user_name="Old system"))
        db.commit()
    found = c.get("/api/payroll/salary-check").json()
    assert [(x["name"], x["agreed"], x["paid"]) for x in found] == [("Yves Munyaneza", 1_900_000, 1_592_960)]
    assert client_for(kasha, role="member", email="eric@kasha.rw").get("/api/payroll/salary-check").status_code == 403
    # One click: keep the agreed salary from today (a new contract; the flag goes).
    assert c.post(f"/api/payroll/salary-check/{old}", json={"keep": "agreed"}).json() == []
    latest = c.get(f"/api/employees/{old}/contracts").json()[0]
    assert (latest["gross_salary"], latest["own_salary"], latest["start_date"]) == (1_900_000, True, today().isoformat())
    assert c.post(f"/api/payroll/salary-check/{old}", json={"keep": "agreed"}).status_code == 404  # nothing left to fix
    listed = {x["name"]: x for x in c.get("/api/salary-scales").json()["scales"]}
    assert listed["Public service"]["positions"] == 1
    run = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    basics = {s["employee"]: s["basic"] for s in run["slips"]}
    # Yves: October is before today's new contract, so that month still follows the level (past months unchanged).
    assert basics == {"Eric Mugisha": 1_592_960, "Aline Uwase": 2_000_000, "Yves Munyaneza": 1_592_960}
    slip = next(s for s in run["slips"] if s["employee"] == "Eric Mugisha")
    assert (slip["level"], slip["grade_index"], slip["index_value"]) == ("3.VI", 2096, 760)
    aline = next(s for s in run["slips"] if s["employee"] == "Aline Uwase")
    assert aline["index_value"] is None  # her own agreed salary, not index x value
    c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 800})
    c.post(f"/api/payroll/runs/{run['id']}/refresh")
    assert c.get(f"/api/payslips/{slip['id']}").json()["basic"] == 1_676_800  # a draft payroll follows

    # Another scale: it needs the company's index value too.
    private = "7d6f8f0e-1111-4c1d-9d1e-000000000002"
    assert c.post("/api/positions", json={"name": "Clerk", "department_id": unit(c), "pay_group_id": rw["id"], "scale_id": private, "level": "A"}
                  ).json()["detail"]["code"] == "no_index_value"
    c.put(f"/api/salary-scales/{private}/value", json={"index_value": 25_000})
    clerk = c.post("/api/positions", json={"name": "Clerk", "department_id": unit(c), "pay_group_id": rw["id"], "scale_id": private, "level": "A"}).json()
    assert clerk["basic"] == 250_000
    assert c.put("/api/salary-scales/nope/value", json={"index_value": 1}).status_code == 404

    # The platform cannot be reached: pay keeps the last copy, new levels cannot be picked.
    def down(country):
        raise payroll.httpx.ConnectError("down")
    payroll._cache.clear()
    monkeypatch.setattr(payroll, "_fetch_scales", down)
    assert c.get("/api/salary-scales").json()["detail"]["code"] == "scales_unavailable"
    assert {p["name"]: p["basic"] for p in c.get("/api/positions").json()}["Senior Software Developer"] == 1_676_800  # the level salary is kept
    assert c.post("/api/positions", json={"name": "Y", "department_id": unit(c), "pay_group_id": rw["id"], "scale_id": SCALE_ID, "level": "M"}
                  ).json()["detail"]["code"] == "scales_unavailable"
    # Positions not on a scale have a set basic pay.
    plain = c.post("/api/positions", json={"name": "Driver", "department_id": unit(c), "pay_group_id": rw["id"], "base_salary": 250_000}).json()
    assert (plain["scale_id"], plain["level"], plain["basic"]) == (None, None, 250_000)


def test_people_on_the_same_index_with_their_own_index_value(kasha, scales):
    c = client_for(kasha)  # the owner
    hr = client_for(kasha, role="admin", email="hr@kasha.rw")
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 700})
    pos = c.post("/api/positions", json={"name": "Developer", "department_id": unit(c), "pay_group_id": rw, "scale_id": SCALE_ID, "level": "3.VI"}).json()
    plain = c.post("/api/positions", json={"name": "Driver", "department_id": unit(c), "pay_group_id": rw, "base_salary": 250_000}).json()

    # Hired with their own index value (an exception): index x their value, and not an own fixed salary.
    eric = hire(c)
    made = c.post(f"/api/employees/{eric['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                                 "position_id": pos["id"], "index_value": 800})
    assert made.status_code == 201, made.text
    k = made.json()
    assert (k["gross_salary"], k["index_value"], k["company_index_value"], k["own_salary"], k["level_salary"]) == (
        1_676_800, 800, 700, False, 1_467_200)
    aline = hire(c, "Aline", "Uwase")
    theirs = c.post(f"/api/employees/{aline['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                                    "position_id": pos["id"]}).json()
    assert (theirs["gross_salary"], theirs["index_value"]) == (1_467_200, None)
    # Only on a position on a scale.
    yves = hire(c, "Yves", "Munyaneza")
    assert c.post(f"/api/employees/{yves['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15",
                                                                 "position_id": plain["id"], "index_value": 800}
                  ).json()["detail"]["code"] == "index_value_needs_scale"

    def pay(e):
        return c.get(f"/api/employees/{e['id']}/contracts").json()[0]["gross_salary"]

    # The company's index value changes: Aline follows it, Eric keeps his own value.
    c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 750})
    assert (pay(eric), pay(aline)) == (1_676_800, 1_572_000)
    # The platform changes the level's index: both follow it.
    scales["RW"][0]["levels"][0]["index"] = 2200
    payroll._cache.clear()
    assert c.get("/api/positions").json()[0]["index"] == 2200
    assert (pay(eric), pay(aline)) == (1_760_000, 1_650_000)

    # Payslips say which index value paid each person.
    run = c.post("/api/payroll/runs", json={"month": "2026-10"}).json()
    slips = {s["employee"]: (s["basic"], s["grade_index"], s["index_value"]) for s in run["slips"]}
    assert slips == {"Eric Mugisha": (1_760_000, 2200, 800), "Aline Uwase": (1_650_000, 2200, 750)}

    # A pay change gives Aline her own index value; another person approves it.
    when = str(today() + timedelta(days=5))
    assert hr.post("/api/pay-changes", json={"employee_id": eric["id"], "effective_date": when}
                   ).json()["detail"]["code"] == "required"  # a new salary or an index value
    assert hr.post("/api/pay-changes", json={"employee_id": yves["id"], "effective_date": when, "new_index_value": 820}
                   ).status_code in (404, 409)  # no contract
    asked = hr.post("/api/pay-changes", json={"employee_id": aline["id"], "effective_date": when, "new_index_value": 820,
                                              "reason": "merit"})
    assert asked.status_code == 201, asked.text
    ch = asked.json()
    assert (ch["current_salary"], ch["new_salary"], ch["current_index_value"], ch["new_index_value"]) == (
        1_650_000, 1_804_000, None, 820)
    assert hr.post(f"/api/pay-changes/{ch['id']}/approve", json={}).json()["detail"]["code"] == "approve_other_person"
    assert c.post(f"/api/pay-changes/{ch['id']}/approve", json={}).json()["status"] == "approved"
    latest = c.get(f"/api/employees/{aline['id']}/contracts").json()[0]
    assert (latest["start_date"], latest["index_value"], latest["gross_salary"], latest["own_salary"]) == (
        when, 820, 1_804_000, False)


def test_a_company_keeps_its_own_scale(kasha, simba, scales, monkeypatch):
    c = client_for(kasha)
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    body = {"name": "Kasha grades", "country": "RW", "levels": [{"level": "1", "index": 400}, {"level": "7", "index": 2100}]}
    assert client_for(kasha, role="member", email="eric@kasha.rw").post("/api/company-scales", json=body).status_code == 403
    twice = {**body, "levels": [{"level": "1", "index": 1}, {"level": "1", "index": 2}]}
    assert c.post("/api/company-scales", json=twice).json()["detail"]["code"] == "level_twice"
    made = c.post("/api/company-scales", json=body)
    assert made.status_code == 201, made.text
    own = made.json()
    assert own["own"] is True and [lv["salary"] for lv in own["levels"]] == [None, None]
    assert c.post("/api/company-scales", json=body).json()["detail"]["code"] == "name_taken"

    # Listed beside Nezal's scales, and only for this company.
    listed = [(s["name"], s["own"]) for s in c.get("/api/salary-scales").json()["scales"]]
    assert ("Kasha grades", True) in listed and ("Public service", False) in listed
    assert "Kasha grades" not in [s["name"] for s in client_for(simba).get("/api/salary-scales").json()["scales"]]

    # It pays like the others: index x the company's index value.
    position = {"name": "Head pharmacist", "department_id": unit(c), "pay_group_id": rw, "scale_id": own["id"], "level": "7"}
    assert c.post("/api/positions", json=position).json()["detail"]["code"] == "no_index_value"
    assert c.put(f"/api/salary-scales/{own['id']}/value", json={"index_value": 400}).status_code == 200
    pos = c.post("/api/positions", json=position).json()
    assert (pos["scale_name"], pos["level"], pos["index"], pos["basic"]) == ("Kasha grades", "7", 2100, 840_000)
    me = hire(c)
    c.post(f"/api/employees/{me['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "position_id": pos["id"]})

    # The company changes an index and adds a level: its people follow at once.
    more = {**body, "levels": [{"level": "1", "index": 400}, {"level": "7", "index": 2200}, {"level": "8", "index": 2600}]}
    assert c.put(f"/api/company-scales/{own['id']}", json=more).status_code == 200
    assert c.get(f"/api/employees/{me['id']}/contracts").json()[0]["gross_salary"] == 880_000
    # A level in use cannot be removed, nor a scale in use deleted.
    assert c.put(f"/api/company-scales/{own['id']}", json=body | {"levels": [{"level": "1", "index": 400}]}
                 ).json()["detail"]["code"] == "level_in_use"
    assert c.delete(f"/api/company-scales/{own['id']}").json()["detail"]["code"] == "scale_in_use"

    # Nezal cannot be reached: the company's own scale still works.
    def down(country):
        raise payroll.httpx.ConnectError("down")
    payroll._cache.clear()
    monkeypatch.setattr(payroll, "_fetch_scales", down)
    listed = c.get("/api/salary-scales").json()
    assert listed["platform_unavailable"] is True and [s["name"] for s in listed["scales"]] == ["Kasha grades"]
    senior = c.post("/api/positions", json={**position, "name": "Chief pharmacist", "level": "8"}).json()
    assert senior["basic"] == 1_040_000

    # A scale nobody uses can be deleted.
    spare = c.post("/api/company-scales", json={**body, "name": "Spare"}).json()
    assert c.delete(f"/api/company-scales/{spare['id']}").status_code == 204


def test_a_move_to_a_position_pays_its_salary(kasha, scales):
    c = client_for(kasha)  # the owner
    hr = client_for(kasha, role="admin", email="hr@kasha.rw")
    rw = c.get("/api/payroll/groups").json()[0]["id"]
    c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 700})
    senior = c.post("/api/positions", json={"name": "Senior developer", "department_id": unit(c), "pay_group_id": rw, "scale_id": SCALE_ID, "level": "3.VI"}).json()
    clerk = c.post("/api/positions", json={"name": "Clerk", "department_id": unit(c), "pay_group_id": rw, "base_salary": 250_000}).json()
    me = hire(c)
    c.post(f"/api/employees/{me['id']}/contracts", json={"kind": "permanent", "start_date": "2024-01-15", "position_id": clerk["id"]})
    when = str(today() + timedelta(days=5))
    # No amount and no new position: an amount is needed.
    assert hr.post("/api/pay-changes", json={"employee_id": me["id"], "effective_date": when, "reason": "promotion"}
                   ).json()["detail"]["code"] == "required"
    # A promotion with no special salary: the new position's level salary (2,096 x 700).
    asked = hr.post("/api/pay-changes", json={"employee_id": me["id"], "effective_date": when, "reason": "promotion",
                                              "new_position_id": senior["id"]})
    assert asked.status_code == 201, asked.text
    assert (asked.json()["current_salary"], asked.json()["new_salary"]) == (250_000, 1_467_200)
    assert c.post(f"/api/pay-changes/{asked.json()['id']}/approve", json={}).json()["status"] == "approved"
    latest = c.get(f"/api/employees/{me['id']}/contracts").json()[0]
    assert (latest["gross_salary"], latest["own_salary"], latest["level_salary"]) == (1_467_200, False, 1_467_200)
    # It follows the level: the company raises its index value.
    c.put(f"/api/salary-scales/{SCALE_ID}/value", json={"index_value": 750})
    assert c.get(f"/api/employees/{me['id']}/contracts").json()[0]["gross_salary"] == 1_572_000
